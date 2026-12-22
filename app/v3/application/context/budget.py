"""One conservative byte measure for all phases of a model request."""
import json


def context_bytes(messages, tools):
    return len(json.dumps({'messages': messages, 'tools': tools}, ensure_ascii=False,separators=(',',':')).encode())
