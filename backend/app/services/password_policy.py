"""首建与本人改密共用的密码部分。用户名可用性由各自入口决定。"""


def eligible(username: str, value: str) -> bool:
    # 不裁剪空格，不改变用户实际提交的密码。先检查长度，再遍历字符。
    if not 15 <= len(value) <= 128 or not value.isprintable():
        return False
    classes = sum(
        any(check(c) for c in value)
        for check in (
            str.islower,
            str.isupper,
            str.isdecimal,
            lambda c: not c.isalnum() and not c.isspace(),
        )
    )
    return classes >= 3 and value.casefold() != username.casefold()
