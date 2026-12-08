# Security Policy

This document describes how to report vulnerabilities in SourceWise and which versions receive security fixes. It is written for users, administrators, and security researchers.

## Supported Versions

| Version | Supported | Notes |
| --- | --- | --- |
| `0.1.x` (`main`) | Yes | Active security patches and dependency updates |
| `< 0.1.0` | No | Pre-release development snapshots |

## Reporting a Vulnerability

Do not open a public GitHub issue for security vulnerabilities. Report findings privately to `security@sourcewise.example` and include:

- Affected component, endpoint, or file path
- Step-by-step reproduction instructions
- Potential impact (for example, tenant boundary bypass, SSRF, or credential exposure)
- Sanitized logs without real tokens or customer data

## Expected Response Time

Maintainers acknowledge private reports within 48 hours, confirm triage severity within 5 business days, and coordinate remediation and disclosure dates with the reporter before publishing an advisory.

## Security Architecture

See [docs/security.md](docs/security.md) for the STRIDE threat model, SSRF rules, MultiFernet token encryption and key rotation, prompt injection mitigations, and password recovery controls.
