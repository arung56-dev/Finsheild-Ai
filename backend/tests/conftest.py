import os

# Test suite opts into development + demo seeding cleanly without altering runtime production defaults
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("ENABLE_DEMO_LOGIN", "true")
os.environ.setdefault("FINSHIELD_SECRET_KEY", "test-secret-key-at-least-32-characters-long-001")
