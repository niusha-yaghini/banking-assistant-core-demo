# Banking Assistant Core

## Project Overview

A model-agnostic, task-oriented conversational AI core
for Persian-language banking services.

The project focuses on architecture research, design,
implementation, and evaluation of a scalable banking
assistant through a Proof of Concept (PoC).

## Project Objectives

- Design a modular and maintainable architecture.
- Evaluate LLM-based and non-LLM-based approaches.
- Support structured multi-turn banking conversations.
- Integrate banking capabilities through MCP.
- Evaluate accuracy, latency, throughput, and scalability.
- Compare the proposed architecture with the existing MVP.

## PoC Scope

- Persian text-based conversations
- Intent detection
- Entity and slot extraction
- Dialogue state management
- Missing information handling
- Ambiguity resolution
- User confirmation
- Balance inquiry
- Money transfer simulation
- Recipient history
- Mock authentication and OTP
- Mock banking APIs
- Unsupported intent handling

## Technical Requirements

- Python 3.12
- FastAPI
- Model Context Protocol (MCP)
- Model-agnostic architecture
- Synthetic datasets
- Automated testing
- Performance and load testing

## Scalability Evaluation

The target system is intended to serve approximately
70,000 users.

The PoC will evaluate:

- Concurrent requests
- Response latency
- Request throughput
- Resource utilization
- Error rate
- Task completion rate
- Session isolation

Production concurrency requirements and infrastructure
capacity will be determined separately.

## Development Environment

- OS: Windows
- Python: 3.12.10
- CPU: Intel Core i7-11700 (8 cores, 16 threads)
- RAM: 32 GB
- GPU: NVIDIA GeForce (2 GB VRAM)
- Development strategy: CPU-first

## Repository Strategy

- main: Stable branch
- poc/architecture: Architecture research and PoC development

## Security and Privacy

- No real banking transactions.
- No real customer data.
- No credentials or secrets in version control.
- Synthetic data and mock banking services only.
- AI-assisted development must comply with company policies.

## Local Setup

Create a virtual environment:

    py -3.12 -m venv .venv

Activate the virtual environment:

    .\.venv\Scripts\Activate.ps1

Upgrade pip:

    python -m pip install --upgrade pip

## Project Status

Project initialization and development environment setup.

Architecture and implementation decisions are subject
to further research and evaluation.

## Access

Private internal company repository.