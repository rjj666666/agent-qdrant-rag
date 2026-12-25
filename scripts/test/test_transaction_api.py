from sqlalchemy.orm import Session
from db.database import SessionLocal, create_chat_record,create_approve_record,ChatSession,ApproveRecord
def test_normal_commit():
    """正常情况：全部执行成功，数据写入数据库"""
    db: Session = SessionLocal()
    try:
        thread_id="test_tx_001"
        create_chat_record(
            db=db,
            thread_id=thread_id,
            user_query="正常事务测试",
            assistant_reply="正常回复"
        )
        create_approve_record(
            db=db,
            thread_id=thread_id,
            tool_name="rag_search",
            tool_args='{"query":"测试"}',
            approved=True
        )
        
        db.commit()
        print("✅ test_normal_commit: commit成功， 两条记录应该入库")
    except Exception as e:
        db.rollback()
        print(f"❌ test_normal_commit 异常：{e}")
    finally:
        db.close()


def test_rollback_when_error():
    """中途抛出异常，触发rollback，两条都不入库"""
    db: Session = SessionLocal()

    try:
        thread_id = "test_tx_002"
        create_chat_record(
            db=db,
            thread_id=thread_id,
            user_query="回滚测试",
            assistant_reply="还没写完就报错"
        )
        create_approve_record(
            db=db,
            thread_id=thread_id,
            tool_name="rag_search",
            tool_args='{"query":"回滚"}',
            approved=True
        )
        # 模拟业务中途崩溃
        1 / 0
        db.commit()
        print("这里不会执行到")
    except Exception as e:
        db.rollback()
        print(f"✅ test_rollback_when_error: 捕获异常，执行rollback，不会写入任何数据，异常信息：{e}")
    finally:
        db.close()


def check_data():
    """查询数据库 ,核对上面两条thresd_id的数据是否符合预期"""
    db: Session = SessionLocal()

    try:
        print("\n==== 数据校验 ====")
        # test_tx_001 应该存在
        chat1 = db.query(ChatSession).filter(ChatSession.thread_id.in_(["test_tx_001", "test_tx_002"])).all()
        approve1 = db.query(ApproveRecord).filter(ApproveRecord.thread_id.in_(["test_tx_001", "test_tx_002"])).all()
        print(f"test_tx_001 对话记录数量： {len(chat1)} (预期=1)")
        print(f"test_tx_001 审批记录数量： {len(approve1)} (预期=1)")

        #test_ts_002 应该一条都没有
        chat2 = db.query(ChatSession).filter(ChatSession.thread_id == "test_tx_002").all()
        approve2 = db.query(ApproveRecord).filter(ApproveRecord.thread_id == "test_tx_002").all()
        print(f"test_tx_002 对话记录数量： {len(chat2)} (预期=0)")
        print(f"test_tx_002 审批记录数量： {len(approve2)} (预期=0)")
    finally:
        db.close()


def clear_test_data():
    """清理测试脏数据，方便反复跑测试"""
    db: Session = SessionLocal()
    try:
       db.query(ChatSession).filter(ChatSession.thread_id.in_(["test_tx_001", "test_tx_002"])).delete()
       db.query(ApproveRecord).filter(ApproveRecord.thread_id.in_(["test_tx_001", "test_tx_002"])).delete()         
       db.commit()
       print("\n🧹 测试数据已清理完毕，可以重新跑!")
    except Exception as e:
        db.rollback()
        print(f"清理失败： {e}")
    finally:
        db.close()


if __name__ == "__main__":
    #1. 先清旧数据
    clear_test_data()

    #2. 正常提交测试
    test_normal_commit()

    #3. 异常回滚测试
    test_rollback_when_error()

    #4.查验结果
    check_data()