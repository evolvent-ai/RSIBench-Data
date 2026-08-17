"""E2B-based Harbor SWE eval through a dedicated Tinker proxy sandbox.

A cloud-only alternative to the local-Docker eval path: the SWE task runs in an
E2B sandbox, and a small tool-call-parsing proxy runs in its own E2B sandbox
(exposed via get_host). Saved tinker:// checkpoints and base model names route
through the Tinker SDK SamplingClient by default. No local Docker, no local
proxy, and the tinker key never enters the task sandbox.

Runtime compatibility target (harbor 0.13.2, tinker 0.25.0):
matplotlib-14623 resolved (reward=1.0), 53-turn agent, zero infra errors.
"""
