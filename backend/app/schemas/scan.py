from pydantic import BaseModel


class StrengthOption(BaseModel):
    """一个白化档位"""

    value: str
    label: str
    # 前端据此把「标准」预选中；只有一项为真
    default: bool = False


class StrengthList(BaseModel):
    """可用的白化档位清单。给前端做下拉框，省得它自己硬编码一份对不上的"""

    strengths: list[StrengthOption]
