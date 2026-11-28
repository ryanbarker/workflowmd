class WorkflowMdError(Exception):
    pass


class WorkflowFileError(WorkflowMdError):
    pass


class _MultiProblemError:
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))  # type: ignore[call-arg]


class MetadataFileError(_MultiProblemError, WorkflowMdError):
    pass


class ExampleValueError(_MultiProblemError, WorkflowMdError):
    pass
