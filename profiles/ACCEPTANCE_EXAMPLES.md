# Sentence measurement examples

## Check sentence boundaries

Count 20 words in this example under the proposed tokenization:

> Inspect the selected project and report each confirmed violation before requesting targeted repairs from the authorized coding agent for review.

Append “today” before the period; count 21 words and flag sentence length.
Preserve the 20-word result when visual wrapping splits the sentence across physical lines.
Count a 21-word prose table cell even without terminal punctuation.
Avoid splitting a decimal, abbreviation, URL, or code identifier into false sentences.

## Literal prose fixtures

The link in the sample text is part of the input.

```text
| Input | Sentence-equivalent units | Expected token counts |
| --- | --- | --- |
| Inspect e.g. two files. | 1 | 4 |
| Inspect a-b and don't retry. | 1 | 5 |
| Inspect café—then retry. | 1 | 4 |
| Inspect version 1.2. Then stop. | 2 | 3, 2 |
| Read [the guide](guide.md). | 1 | 3 |
| Run `python -m pytest`. | 1 | 2 |
| Inspect `a.b` at https://example.test/x. | 1 | 4 |
| Inspect 日本語. | 1 | 2 |
```
