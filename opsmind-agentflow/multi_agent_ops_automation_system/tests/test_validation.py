import pytest
from pydantic import ValidationError

from multi_agent_ops.models import TaskSpec, WorkflowCreateRequest


def test_duplicate_task_ids_are_rejected():
    with pytest.raises(ValidationError):
        WorkflowCreateRequest(
            name="bad",
            objective="duplicate ids",
            tasks=[
                TaskSpec(id="a", agent="x", description="a"),
                TaskSpec(id="a", agent="x", description="a again"),
            ],
        )


def test_unknown_dependency_is_rejected():
    with pytest.raises(ValidationError):
        WorkflowCreateRequest(
            name="bad",
            objective="unknown dependency",
            tasks=[TaskSpec(id="a", agent="x", description="a", depends_on=["missing"])],
        )


def test_cycle_is_rejected():
    with pytest.raises(ValidationError):
        WorkflowCreateRequest(
            name="bad",
            objective="cycle",
            tasks=[
                TaskSpec(id="a", agent="x", description="a", depends_on=["b"]),
                TaskSpec(id="b", agent="x", description="b", depends_on=["a"]),
            ],
        )
