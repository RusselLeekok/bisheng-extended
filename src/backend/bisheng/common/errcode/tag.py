from .base import BaseErrorCode


# Label module related return error code, function module code:107
class TagExistError(BaseErrorCode):
    Code: int = 10700
    Msg: str = 'Tag already exist'


class TagNotExistError(BaseErrorCode):
    Code: int = 10701
    Msg: str = 'No tags found'


class TagNameEmptyError(BaseErrorCode):
    Code: int = 10702
    Msg: str = 'Tag name cannot be empty'


class TagSchemaNotReadyError(BaseErrorCode):
    Code: int = 10703
    Msg: str = 'Knowledge tag schema is not migrated'
