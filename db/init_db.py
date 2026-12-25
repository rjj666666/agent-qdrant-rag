from db.models import SessionLocal, Team, User, TeamMembership, create_tables
import bcrypt
import uuid


def get_password_hash(password: str) -> str:
    pwd_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    hashed_bytes = bcrypt.hashpw(pwd_bytes, salt)
    return hashed_bytes.decode("utf-8")


def init_demo_data():
    db = SessionLocal()
    try:
        demo_team_id = "team-demo-001"
        exist_team = db.query(Team).filter(Team.team_id == demo_team_id).first()
        if not exist_team:
            team = Team(
                team_id=demo_team_id,
                team_name="演示团队",
                status="enable"
            )
            db.add(team)
            print(f"✅ 创建演示团队 {demo_team_id}")

        # 管理员账号
        admin_uid = "user-admin-001"
        exist_admin = db.query(User).filter(User.user_id == admin_uid).first()
        if not exist_admin:
            admin = User(
                user_id=admin_uid,
                username="admin",
                password_hash=get_password_hash("Admin@123456")
            )
            db.add(admin)
            db.flush()  # 先落库，保证用户存在，再建成员关系

            # 加入团队，角色 auditor
            mem_admin = TeamMembership(
                team_id=demo_team_id,
                user_id=admin_uid,
                role="auditor"
            )
            db.add(mem_admin)
            print(f"✅ 创建管理员 auditor admin / Admin@123456")

        # 普通演示用户
        user_uid = "user-demo-001"
        exist_user = db.query(User).filter(User.user_id == user_uid).first()
        if not exist_user:
            normal_user = User(
                user_id=user_uid,
                username="demo-user",
                password_hash=get_password_hash("User@123456")
            )
            db.add(normal_user)
            db.flush()

            mem_user = TeamMembership(
                team_id=demo_team_id,
                user_id=user_uid,
                role="user"
            )
            db.add(mem_user)
            print(f"✅ 创建普通用户 demo-user / User@123456")

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    create_tables()
    init_demo_data()
    print("🎉 数据库初始化完成，演示账号就绪！")
