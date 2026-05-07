"""Common module — shared contracts, interfaces, and infrastructure.

Submodules:
  config/      — Hydra + OmegaConf → Pydantic bridge
  step/        — StepConfig, StepOutput, step_command(), DI helpers
  interfaces/  — Cross-step ABCs (BaseGraphStore, BaseVectorStore, etc.)
  contracts/   — Domain models (PrincipalContext, PolicyDecision, SourceRef, etc.)
  logging/     — structlog + Rich setup, get_logger(), visual helpers
"""
