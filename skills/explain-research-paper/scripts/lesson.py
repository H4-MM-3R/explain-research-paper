"""Check the structure of lesson.md: parts, names, concept order and scene boundaries. It cannot judge the teaching."""
import argparse
import re
import sys
from pathlib import Path

SECTIONS = ('Source', 'Viewer', 'Central question', 'Concepts', 'Running example', 'Visual vocabulary', 'Story', 'Scenes', 'Evidence', 'Limits')
FIELDS = ('Purpose', 'Teaches', 'Incoming', 'Beats', 'Source', 'Outgoing', 'Next')


def names(text):
    return re.findall(r'`([\w.-]+)`', text)


def sections(text, level):
    """Return {heading: body} for headings of one level."""
    parts = re.split(rf'^{"#" * level} (.+)$', text, flags=re.M)
    return {title.strip(): body for title, body in zip(parts[1::2], parts[2::2])}


def fields(body):
    """Return {name: text} for lines such as "- Purpose: ...", with the lines that belong to them."""
    return {m[1]: m[2].strip() for m in re.finditer(r'^- (\w+):(.*?)(?=^- \w+:|\Z)', body, re.M | re.S)}


def check(text):
    """Return a list of problems."""
    problems, parts = [], sections(text, 2)
    problems += [f'Section "{s}" is missing or empty' for s in SECTIONS if not parts.get(s, '').strip()]
    if re.search(r'<[a-z][^>\n]* [^>\n]*>', text, re.I):
        problems.append('The plan still has placeholders of the template in <...>')

    concepts = {}
    for line in re.findall(r'^\d+\. (.+)$', parts.get('Concepts', ''), re.M):
        found = names(line)
        if not found or 'Needs:' not in line:
            problems.append(f'Concept needs a name in `...` and "Needs:": {line[:60]}')
            continue
        needed = names(line.split('Needs:')[1])
        problems += [f'Concept `{found[0]}` needs `{n}`, which is not above it' for n in needed if n not in concepts]
        if found[0] in concepts:
            problems.append(f'Concept `{found[0]}` is defined twice')
        concepts[found[0]] = needed

    things = [names(row)[0] for row in parts.get('Visual vocabulary', '').splitlines() if row.startswith('| `') and names(row)]
    problems += [f'`{t}` is twice in the visual vocabulary' for t in sorted({t for t in things if things.count(t) > 1})]

    taught, before, last, seen = set(), None, 0, set()
    for title, body in sections(parts.get('Scenes', ''), 3).items():
        match = re.match(r'Scene (\d+)', title)
        if not match:
            problems.append(f'Scene heading needs a number, such as "Scene 01: ...": {title}')
            continue
        scene, data = f'Scene {match[1]}', fields(body)
        if int(match[1]) <= last:
            problems.append(f'{scene} is not after the scene above it' + (', or its number is used twice' if int(match[1]) == last else ''))
        last = int(match[1])
        problems += [f'{scene} has no "{f}"' for f in FIELDS if not data.get(f)]
        if len(re.findall(r'^\s*\d+\. ', data.get('Beats', ''), re.M)) < 2:
            problems.append(f'{scene} needs at least two beats')
        incoming, outgoing = (set(names(data.get(f, ''))) for f in ('Incoming', 'Outgoing'))
        problems += [f'{scene} uses `{t}`, which is not in the visual vocabulary' for t in sorted((incoming | outgoing) - set(things))]
        if before is not None:
            problems += [f'{scene} receives `{t}`, but the scene before does not leave it' for t in sorted(incoming - before)]
        elif incoming:
            problems.append(f'{scene} is the first scene, so it cannot receive objects')
        seen |= incoming | outgoing | set(names(data.get('Beats', '')))
        for concept in names(data.get('Teaches', '')):
            if concept not in concepts:
                problems.append(f'{scene} teaches `{concept}`, which is not in the list of concepts')
                continue
            taught.add(concept)
            problems += [f'{scene} teaches `{concept}` before `{n}`' for n in concepts[concept] if n not in taught]
        before = outgoing
    if not last:
        problems.append('There are no scenes')
    problems += [f'No scene teaches `{c}`' for c in concepts if c not in taught]
    problems += [f'No scene uses `{t}` of the visual vocabulary' for t in dict.fromkeys(things) if t not in seen]
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lesson', type=Path)
    args = parser.parse_args(argv)
    try:
        problems = check(args.lesson.read_text(encoding='utf-8'))
    except OSError as e:
        parser.error(str(e))
    print('\n'.join(problems) if problems else 'The structure is complete. Now review the teaching, see references/teaching.md.')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
