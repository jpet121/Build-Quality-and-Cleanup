from pathlib import Path
import ast
import re
import unicodedata

from common import issue, limit_findings, matches, read_source

ABBREVIATIONS = re.compile(r'(?<!\w)(?:e\.g\.|i\.e\.|Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.|vs\.|etc\.)(?!\w)', re.I)
CONNECTORS = "'’\u002d\u2010\u2011"
CODE = re.compile(r'`+([^`]+)`+')
LINK = re.compile(r'!?\[([^\]]+)\]\([^\n)]+\)')


def word_tokens(text):
    tokens, current = [], ""
    for char, next_character in zip(text, text[1:] + " "):
        letter = unicodedata.category(char)[0] in {"L", "M", "N"}
        following = unicodedata.category(next_character)[0] in {"L", "M", "N"}
        join = char in CONNECTORS and current and following
        if letter or join:
            current += char
        elif current:
            tokens.append(current)
            current = ""
    if current:
        tokens.append(current)
    return tokens


def sentence_tokens(text):
    text = LINK.sub(r"\1", text)
    chunks = []
    start = 0
    for match in CODE.finditer(text):
        chunks.append(text[start:match.start()])
        content = match.group(1)
        try:
            node = ast.parse(content, mode="eval").body
            natural = (
                isinstance(getattr(node, 'value', None), str)
                and len(word_tokens(node.value)) > 1
            )
            replacement = content if natural else " ProtectedToken "
        except SyntaxError:
            command = re.match(r"^(?:python|cargo|git|node|pip|py|rustc)\b", content)
            replacement = " ProtectedToken " if command else content

        chunks.append(replacement)
        start = match.end()
    chunks.append(text[start:])
    text = "".join(chunks)
    chunks = []
    start = 0
    for match in re.finditer(r"https?://[^\s<>]+", text):
        chunks.append(text[start:match.start()])
        chunks.append(" ProtectedToken ")
        start = match.start() + len(match.group().rstrip(".!?,;:"))
    chunks.append(text[start:])
    text = "".join(chunks)
    text = ABBREVIATIONS.sub(" ProtectedToken ", text)
    text = re.sub(r"\d+(?:\.\d+)+", " ProtectedToken ", text)
    return list(filter(None, map(word_tokens, re.split(r"[.!?]+", text))))


def table_cells(line):
    cells = []
    current = ""
    fence = 0
    tokens = re.findall(r"`+|\\.|[^`\\]+|\\$", line)
    for token in tokens:
        marker = token.startswith('`')
        if marker:
            width = len(token)
            transitions = {
                0: width,
                width: 0,
            }
            fence = transitions.get(fence, fence)
            current += token
            continue
        escaped = token.startswith('\\')
        if fence or escaped:
            current += token
            continue
        parts = token.split("|")
        parts[0] = current + parts[0]
        cells.extend(parts[:-1])
        current = parts[-1]
    cells.append(current)
    return [cell.strip() for cell in cells if cell.strip()]


def fenced_lines(text):
    fence = None
    code_languages = {
        "python", "py",
        "rust", "rs",
        "json",
        "jsonl",
        "toml",
        "bash",
        "sh",
        "powershell",
        "ps1",
        "javascript",
        "js",
        "html",
        "css",
    }
    for number, original in enumerate(text.splitlines(), 1):
        line = original.strip()
        marker = re.match(r"^(`{3,}|~{3,})(.*)", line)
        if fence is None:
            if marker:
                character = re.escape(marker[1][0])
                closing = re.compile(character + "{" + str(len(marker[1])) + r",}\s*$")
                skip = marker[2].strip().lower() in code_languages
                fence = closing, skip
                yield number, ""
                continue
            yield number, line
            continue
        closing, skip = fence
        if closing.fullmatch(line):
            fence = None
            yield number, ""
            continue
        if not skip:
            yield number, line
    if fence is not None:
        raise ValueError('Unclosed fence leaves prose coverage incomplete')


def prose_blocks(text):
    """Yield prose units and original source locations.

    Retain the first location when joining wrapped paragraphs.
    Propagate unclosed fence errors to the coverage gate.
    """
    pending, start = [], 1
    for number, line in fenced_lines(text):
        structural = re.match(r'^(?:$|[|:\s-]+$|#{1,6}\s|[-+*]\s|\d+[.)]\s|\|)', line)
        if structural:
            if pending:
                yield start, " ".join(pending)
                pending = []
            cleaned = re.sub(
                r'^(?:#{1,6}\s+|[-+*]\s+|\d+[.)]\s+|>\s*)|^[|:\s-]+$',
                '',
                line,
            )
            parser = table_cells if line.startswith('|') else str.splitlines
            yield from ((number, unit) for unit in parser(cleaned))
            continue
        if not pending:
            start = number
        pending.append(re.sub(r"^>\s*", "", line))
    if pending:
        yield start, " ".join(pending)


def inspect_document(text, path, offset=0, physical_lines=None):
    findings, counts = [], []
    lines = len(text.splitlines()) if physical_lines is None else physical_lines
    findings.extend(limit_findings('REQ-20', path, lines, 120, 'Document/prompt exceeds line limit'))
    try:
        blocks = list(prose_blocks(text))
    except ValueError as error:
        return findings + [issue(
            'REQ-31', path, str(error), 'complete prose coverage',
            'Cannot parse prose completely', 'unverified',
            request_type='capability', baseline_blocking=True,
        )], []
    passages = []
    for index, (line, block) in enumerate(blocks, 1):
        locator = f"line:{line + offset}:unit:{index}"
        if block.strip():
            passages.append({'locator': locator, 'text': block})
        for tokens in sentence_tokens(block):
            counts.append(len(tokens))
            findings.extend(limit_findings(
                'REQ-21', path, len(tokens), 20,
                'Sentence-equivalent unit exceeds word limit', locator,
            ))
    for number in range(22, 26):
        if passages:
            findings.append(issue(
                f'REQ-{number:02}', path, {'passages': passages},
                'preserved meaning and concise imperative prose',
                'Review every listed passage in this file', 'unverified',
            ))
    return findings, counts


def inspect_text(snapshot, embedded=()):
    findings, counts, documents = [], [], 0
    for record in snapshot['files']:
        path = record['path']
        if record['role'] != 'maintained':
            continue
        document = Path(path).suffix.lower() in {'.md', '.txt'}
        document |= matches(path, snapshot['configuration']['document_globs'])
        if not document:
            continue
        try:
            text = read_source(snapshot, path).decode('utf-8')
            issues, tokens = inspect_document(text, path)
            findings.extend(issues)
            counts.extend(tokens)
            documents += 1
        except (OSError, UnicodeError) as error:
            findings.append(issue('REQ-21', path, str(error), 'lossless document text',
                                  'Cannot inspect document', 'unverified'))
    declared, problems = embedded_documents(snapshot)
    findings.extend(problems)
    for document in [*embedded, *declared]:
        issues, tokens = inspect_document(document['text'], document['path'], document['offset'], document['physical_lines'])
        findings.extend(issues)
        counts.extend(tokens)
    findings = list({item['finding_id']: item for item in findings}.values())
    return findings, {'documents': documents, 'prose_units': len(counts),
                      'max_sentence_words': max([0] + counts)}


def embedded_documents(snapshot):
    documents = []
    findings = []
    for span in snapshot["configuration"]["embedded_prose"]:
        path = span["path"]
        try:
            lines = read_source(snapshot, path).decode("utf-8").splitlines()
        except (OSError, UnicodeError, ValueError) as error:
            findings.append(issue(
                "REQ-31",
                path,
                str(error),
                "readable captured prose",
                "Cannot inspect embedded prose",
                "unverified", request_type='capability'))
            continue
        if span["end_line"] > len(lines):
            findings.append(
                issue(
                    "REQ-21", path, span, "valid prose span", "Prose locator is stale", "unverified"
                )
            )
            continue
        documents.append(
            {
                "path": path,
                "text": "\n".join(lines[span["start_line"] - 1 : span["end_line"]]),
                "offset": span["start_line"] - 1,
                "physical_lines": span["end_line"] - span["start_line"] + 1,
            }
        )
    return documents, findings
