#!/usr/bin/env python3
from app import create_app
from app.retrieval.tasks import TaskRunner
import time, logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = create_app()

with app.app_context():
    print("🔍 TaskRunner Status:")
    print(f"   Initialized: {TaskRunner._initialized}")
    print(f"   Executor: {TaskRunner._executor}")
    print(f"   Executor type: {type(TaskRunner._executor)}")
    
    # Test task submission
    def test_task():
        logger.info("🎯 TEST TASK RUNNING!")
        time.sleep(2)
        logger.info("✅ TEST TASK COMPLETED!")
        return "success"
    
    print("\n📤 Submitting test task...")
    task_id = TaskRunner.submit(test_task)
    print(f"   Task ID: {task_id}")
    
    print("\n⏳ Waiting 5 seconds for task to complete...")
    time.sleep(5)
    
    status = TaskRunner.get_task_status(task_id)
    print(f"\n📋 Task status: {status}")

