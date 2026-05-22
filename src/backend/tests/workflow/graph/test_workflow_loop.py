import pytest
from unittest.mock import MagicMock, patch

# 预加载 workflow service 以打破在单元测试启动下的循环导入
import bisheng.api.services.workflow
from bisheng.workflow.graph.workflow import Workflow, active_workflow_ids
from bisheng.workflow.common.workflow import WorkflowStatus

@pytest.fixture(autouse=True)
def mock_graph_engine():
    with patch("bisheng.workflow.graph.workflow.GraphEngine") as mock:
        yield mock

def test_workflow_self_loop():
    """
    测试单个工作流自调用（A -> A）
    """
    active_workflow_ids.set(())
    
    wf = Workflow(workflow_id="wf_A")
    
    # 模拟在执行时自调用
    def mock_run_self():
        wf.run() # 再次运行自身
        
    wf.graph_engine = MagicMock()
    wf.graph_engine.run.side_effect = mock_run_self
    wf.graph_engine.status = WorkflowStatus.RUNNING.value
    
    with pytest.raises(Exception) as exc_info:
        wf.run()
        
    assert "检测到工作流循环/递归调用" in str(exc_info.value)
    # 验证异常退出后调用栈被清空
    assert active_workflow_ids.get() == ()

def test_workflow_cycle_loop():
    """
    测试两个工作流循环调用（A -> B -> A）
    """
    active_workflow_ids.set(())
    
    wf_A = Workflow(workflow_id="wf_A")
    wf_B = Workflow(workflow_id="wf_B")
    
    # A 调 B
    def run_A():
        wf_B.run()
    
    # B 调 A
    def run_B():
        wf_A.run()
        
    wf_A.graph_engine = MagicMock()
    wf_A.graph_engine.run.side_effect = run_A
    wf_A.graph_engine.status = WorkflowStatus.RUNNING.value
    
    wf_B.graph_engine = MagicMock()
    wf_B.graph_engine.run.side_effect = run_B
    wf_B.graph_engine.status = WorkflowStatus.RUNNING.value
    
    with pytest.raises(Exception) as exc_info:
        wf_A.run()
        
    assert "检测到工作流循环/递归调用" in str(exc_info.value)
    assert "wf_A" in str(exc_info.value)
    # 验证清理
    assert active_workflow_ids.get() == ()

def test_workflow_deep_nesting_success():
    """
    测试正常的多级深度嵌套调用（A -> B -> C），不应该抛出异常
    """
    active_workflow_ids.set(())
    
    wf_A = Workflow(workflow_id="wf_A")
    wf_B = Workflow(workflow_id="wf_B")
    wf_C = Workflow(workflow_id="wf_C")
    
    # C 正常结束
    wf_C.graph_engine = MagicMock()
    wf_C.graph_engine.status = WorkflowStatus.SUCCESS.value
    wf_C.graph_engine.reason = "C success"
    
    # B 调 C
    def run_B():
        status, reason = wf_C.run()
        wf_B.graph_engine.status = status
        wf_B.graph_engine.reason = reason
        
    wf_B.graph_engine = MagicMock()
    wf_B.graph_engine.run.side_effect = run_B
    wf_B.graph_engine.status = WorkflowStatus.RUNNING.value
    
    # A 调 B
    def run_A():
        status, reason = wf_B.run()
        wf_A.graph_engine.status = status
        wf_A.graph_engine.reason = reason
        
    wf_A.graph_engine = MagicMock()
    wf_A.graph_engine.run.side_effect = run_A
    wf_A.graph_engine.status = WorkflowStatus.RUNNING.value
    
    status, reason = wf_A.run()
    assert status == WorkflowStatus.SUCCESS.value
    assert active_workflow_ids.get() == ()
