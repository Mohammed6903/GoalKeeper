"""The LLM judgment layer — the only modules that call Gemini.

Each module assembles a factual payload from the deterministic store, asks the model for a
typed draft (see agents/schemas.py), then converts and applies it through `Service` after the
user reviews. Nothing the model returns is persisted blindly.
"""
