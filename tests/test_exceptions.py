import pytest

from workflowmd.exceptions import (
    ExampleValueError,
    MetadataFileError,
    WorkflowFileError,
    WorkflowMdError,
)


@pytest.mark.parametrize(
    "error_class", [WorkflowFileError, MetadataFileError, ExampleValueError]
)
def test_errors_subclass_workflowmd_error(error_class):
    # When
    is_subclass = issubclass(error_class, WorkflowMdError)

    # Then
    assert is_subclass


def test_workflow_file_error_is_a_single_message():
    # When
    error = WorkflowFileError("not a reusable workflow")

    # Then
    assert str(error) == "not a reusable workflow"
    assert not hasattr(error, "problems")


@pytest.mark.parametrize("error_class", [MetadataFileError, ExampleValueError])
def test_multi_problem_errors_store_problems(error_class):
    # When
    error = error_class(["first", "second"])

    # Then
    assert error.problems == ["first", "second"]
    assert str(error) == "first\nsecond"
