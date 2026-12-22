"""从后端目录运行：python scripts/set_password.py admin。交互式初始化或更新本机账号密码。"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.user import User


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    username = parser.parse_args().username
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None and username != "admin":
            parser.exit(1, "账号不存在；首次初始化请指定 admin。\n")
        password = getpass.getpass("新密码（至少 12 个字符）: ")
        if len(password) < 12 or len(password.encode()) > 72:
            parser.exit(1, "密码需至少 12 个字符，UTF-8 编码后最多 72 字节。\n")
        if getpass.getpass("再次输入新密码: ") != password:
            parser.exit(1, "两次密码不一致。\n")
        digest = hash_password(password)
        if user is None:
            db.add(User(username=username, role="admin", password_hash=digest))
        else:
            user.password_hash = digest
            # SQLite 触发器也覆盖其他连接直接改密的情况，两者都基于更新前版本。
            user.session_version = User.session_version + 1
        db.commit()
    print("账号密码已保存。")


if __name__ == "__main__":
    main()
