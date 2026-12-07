"""CLI utility to create FinShield AI users in production/staging without demo seeding."""

import argparse
import os

from app.database import SessionLocal
from app.models.entities import Role, User
from app.utils.security import hash_password


def create_user(username: str, email: str, full_name: str, password: str, role: str) -> User:
    db = SessionLocal()
    try:
        role_obj = db.query(Role).filter(Role.name == role).first()
        if not role_obj:
            raise ValueError(f"Role '{role}' does not exist; run migrations and seed roles first.")
        if db.query(User).filter((User.username == username) | (User.email == email)).first():
            raise ValueError(f"User '{username}' or email '{email}' already exists.")
        user = User(
            username=username,
            email=email,
            full_name=full_name,
            hashed_password=hash_password(password),
            role=role,
            role_id=role_obj.id,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a FinShield AI user.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", required=True)
    parser.add_argument("--role", default="analyst", choices=["admin", "analyst", "investigator"])
    parser.add_argument("--password", default=os.environ.get("FINSHIELD_USER_PASSWORD", ""))
    args = parser.parse_args()
    if not args.password or len(args.password) < 8:
        raise SystemExit("Provide --password (>=8 chars) or set FINSHIELD_USER_PASSWORD env var.")
    u = create_user(args.username, args.email, args.full_name, args.password, args.role)
    print(f"Created user id={u.id} username={u.username} role={u.role}")
