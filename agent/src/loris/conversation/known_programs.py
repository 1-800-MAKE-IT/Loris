"""The programs that change files, by what they do, and how their options are written.

Contract
--------
Tables only, for ``command_targets.py``:
- ``REMOVERS``, ``CHANGERS``, ``RIGHTS``, ``MOVERS``, ``WRITERS``, ``COPIERS`` and
  ``INTERPRETERS``: names of programs of bash, ``cmd`` and PowerShell, in lower case;
- ``SLASH_OPTIONS`` and ``SLASH_OPTION``: the programs whose options begin with ``/``, and those;
- ``WHOLE_FOLDER`` and ``MIRRORS``: the options that make a command change all that is in a folder;
- ``OPTIONS_WITH_VALUE``: by program, the options whose value is not a path that changes;
- ``PICKS_FILES``: the options of a listing command that pick files by a rule, and
  ``PICKS_ALL``: the values with which they pick everything, or that are the next option;
- ``DESTINATION``: by program, the options that say where the result goes;
- ``REMOVED_IN_CODE``: a path that a line of Python or JavaScript removes.

This module does NOT hold any rule.
"""

import re
from collections.abc import Mapping
from typing import Final

from loris.conversation.shell_words import names

REMOVERS: Final = names("rm rmdir rd del erase unlink shred rimraf remove-item ri clear-content")
CHANGERS: Final = names("ren rename rename-item rni truncate")
RIGHTS: Final = names("chmod chown chgrp icacls takeown attrib")
MOVERS: Final = names("mv move move-item mi")
WRITERS: Final = names("set-content add-content out-file new-item")
COPIERS: Final = names("cp copy copy-item xcopy rsync install ln robocopy")
INTERPRETERS: Final = names("python python3 py node")

# Their options begin with `/`, so such a word is not a path.
SLASH_OPTION: Final = re.compile(r"/{1,2}[a-z?]+(?::.*)?", re.I)
SLASH_OPTIONS: Final = names(
    "rmdir rd del erase move ren icacls takeown attrib copy xcopy robocopy"
)
WHOLE_FOLDER: Final = re.compile(r"-\w*R\w*|--recursive|/[rst]", re.I)
# The options whose value is neither a file nor a folder that is changed.
TEXT_OF_WRITER: Final = re.compile(
    r"-(?:itemtype|type|encoding|value|name|inputobject|width|stream|filter)", re.I
)
OPTIONS_WITH_VALUE: Final[Mapping[str, re.Pattern[str]]] = {
    **dict.fromkeys(WRITERS, TEXT_OF_WRITER),
    "sed": re.compile(r"-\w*[ef]|--expression|--file"),
    "git": re.compile(r"-[Cc]"),
    "touch": re.compile(r"-[rdt]|--reference|--date"),
}
# Without `-path`: in PowerShell that is the folder itself.
PICKS_FILES: Final = re.compile(
    r"-(?:i?name|i?wholename|i?regex|[acm]time|[acm]min|size|filter|include)", re.I
)
PICKS_ALL: Final = re.compile(r"\*(?:\.\*)?|-[a-z]+", re.I)
MIRRORS: Final = re.compile(r"/mir|/purge|--delete(?:-\w+)?", re.I)

# The options that say where the result goes.
DESTINATION: Final[Mapping[str, re.Pattern[str]]] = {
    "cp": re.compile(r"-t|--target-directory"),
    "install": re.compile(r"-t|--target-directory"),
    "tar": re.compile(r"-?[a-z]*C|--directory"),
    "curl": re.compile(r"-\w*o|--output"),
    "wget": re.compile(r"-\w*[OP]"),
    "unzip": re.compile(r"-d"),
    **dict.fromkeys(WRITERS, re.compile(r"-(?:file|literal)?path", re.I)),
    "copy-item": re.compile(r"-destination", re.I),
    "expand-archive": re.compile(r"-destinationpath", re.I),
}

REMOVED_IN_CODE: Final = re.compile(r"(?:rmtree|os\.remove|unlink|rmdir)\(\s*r?['\"]([^'\"]+)['\"]")
