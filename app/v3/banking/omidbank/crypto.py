"""Hybrid encryption described in Encryption-omidbank.pdf pp.3-5.
RSA padding IS documented: PKCS#1 v1.5, NOT OAEP. RSA plaintext is the UTF-8
Base64 text of the AES key, NOT its raw 32 bytes. GCM serialization is not
shown in the document; caller must select a confirmed layout explicitly.
"""
from __future__ import annotations
import base64
import json
import os
from pathlib import Path
from .strict_json import loads as strict_loads
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

LAYOUTS = ('nonce-tag-ciphertext','nonce-ciphertext-tag')
class CryptoError(ValueError): pass

def b64(data: bytes) -> str:
    return base64.b64encode(data).decode('ascii')

def unb64(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (ValueError, TypeError) as exc:
        raise CryptoError('Invalid encrypted payload') from exc

def public_key(path):
    key=serialization.load_pem_public_key(Path(path).read_bytes())
    if not isinstance(key,rsa.RSAPublicKey) or key.key_size < 2048:
        raise CryptoError('An RSA public key of at least 2048 bits is required')
    return key

def private_key(path):
    key=serialization.load_pem_private_key(Path(path).read_bytes(),password=None)
    if not isinstance(key,rsa.RSAPrivateKey) or key.key_size < 2048:
        raise CryptoError('An RSA private key of at least 2048 bits is required')
    return key

def encrypt_data(payload, key:bytes, layout:str) -> str:
    if layout not in LAYOUTS or len(key)!=32: raise CryptoError('Invalid encryption configuration')
    raw=json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
    nonce=os.urandom(12)
    ct_tag=AESGCM(key).encrypt(nonce,raw,None)
    ct,tag=ct_tag[:-16],ct_tag[-16:]
    return b64(nonce+tag+ct if layout=='nonce-tag-ciphertext' else nonce+ct+tag)

def decrypt_data(payload:str, key:bytes, layout:str):
    try:
        if layout not in LAYOUTS or len(key)!=32: raise ValueError()
        raw=unb64(payload)
        if len(raw)<28: raise ValueError()
        nonce=raw[:12]
        tag,ct=(raw[12:28],raw[28:]) if layout=='nonce-tag-ciphertext' else (raw[-16:],raw[12:-16])
        plaintext=AESGCM(key).decrypt(nonce,ct+tag,None)
        return strict_loads(plaintext)
    except Exception as exc:
        raise CryptoError('Invalid encrypted payload') from exc

def seal(payload, rsa_public_key, layout:str):
    aes_key=os.urandom(32)
    encrypted_key=rsa_public_key.encrypt(b64(aes_key).encode('utf-8'),padding.PKCS1v15())
    return {'encryptedKey':b64(encrypted_key),'encryptedData':encrypt_data(payload,aes_key,layout)},aes_key

def unseal(envelope, rsa_private_key, layout:str):
    try:
        key_text=rsa_private_key.decrypt(unb64(envelope['encryptedKey']),padding.PKCS1v15())
        key=unb64(key_text.decode('utf-8'))
        if len(key)!=32: raise ValueError()
        return decrypt_data(envelope['encryptedData'],key,layout),key
    except Exception as exc:
        # Same public error for RSA / GCM / JSON failures: no decryption oracle detail.
        raise CryptoError('Invalid encrypted payload') from exc

def encode_response(payload,key,layout,wrapper):
    if key is None or wrapper=='plain': return payload
    ciphertext=encrypt_data(payload,key,layout)
    if wrapper=='encryptedData': return {'encryptedData':ciphertext}
    if wrapper=='json-string': return ciphertext
    raise CryptoError('Invalid response wrapper configuration')

def decode_response(payload,key,layout,wrapper):
    # Documented authorization errors can be plaintext even for encrypted routes.
    if isinstance(payload,dict) and payload.get('isSuccess') is False: return payload
    if key is None or wrapper=='plain': return payload
    if wrapper=='encryptedData':
        if not isinstance(payload,dict) or set(payload)!={'encryptedData'}: raise CryptoError('Unexpected response wrapper')
        return decrypt_data(payload['encryptedData'],key,layout)
    if wrapper=='json-string' and isinstance(payload,str): return decrypt_data(payload,key,layout)
    raise CryptoError('Unexpected response wrapper')
