
from base64 import b64decode


def decode_base64_file(raw_content: str, raw_mime: str | None = None) -> tuple[bytes, str | None]:
    """
    Decode a Base64-encoded file payload, supporting both raw Base64 strings and
    `data:<mime>;base64,<payload>` data URLs.

    :param raw_content: Base64 string or data URL.
    :param raw_mime: Optional explicit MIME type sent alongside the content.
    :return: Tuple of `(decoded_bytes, resolved_mime)`.
    """
    content_str = raw_content.strip()
    detected_mime = raw_mime
    if content_str.startswith("data:") and ";base64," in content_str:
        header, content_str = content_str.split(";base64,", 1)
        if not detected_mime:
            detected_mime = header[len("data:"):].strip() or None
    return b64decode(content_str.encode("utf-8")), detected_mime


def qs_distinct(qs,  lambda_function):
    """
        Returns a list of distinct values got from lambda_function return
    """
    s=set()
    for o in qs:
        s.add(lambda_function(o))
    return list(s)

def qs_dict(qs, lambda_function):
    """
        Returns a dict generated from qs, where keys is the result of the lambda_function
    """
    d={}
    for o in qs:
        d[lambda_function(o)]=o
    return d

def string2list_of_integers(s, separator=", "):
    """Convers a string of integer separated by comma, into a list of integer"""
    arr=[]
    if s!="":
        arrs=s.split(separator)
        for a in arrs:
            arr.append(int(a))
    return arr


def list_of_integers2string(arr, separator=", "):
    """Convers a list of integer into a string of integer separated by comma"""
    s=""
    if len(arr)>0:
        s=str(arr[0])
        for a in arr[1:]:
            s=s+separator+str(a)
    return s