class PipelineError(Exception):
    """An actionable input/configuration error."""


class IngestionError(PipelineError):
    pass


class ConfigurationError(PipelineError):
    pass
