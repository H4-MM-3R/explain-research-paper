"""Check the structure of lesson.md: parts, names, concept order, scene boundaries, contributions and terms. It cannot judge the teaching.

With --scenes, also list where the scene code names each term. That is only a hint: look at a frame to know what the viewer sees.
"""
import argparse
import ast
import re
import sys
from pathlib import Path

SECTIONS = ('Source', 'Research problem', 'Contributions', 'Viewer', 'Central question', 'Concepts', 'Terms', 'Running example', 'Formal core',
            'Visual vocabulary', 'Story', 'Scenes', 'Evidence', 'Limits', 'Recap')
ROLES = ('essential', 'supporting', 'background')
DEPTHS = ('core', 'supporting', 'background')
STEPS = ('Known', 'New', 'Depth')  # Newer plans have these for each scene. Older ones have none of them.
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


def terms(text):
    """Return (term, role, scene) for each row of the table of terms. The scene is None if the cell has no number."""
    rows = [[c.strip() for c in line.strip().strip('|').split('|')] for line in sections(text, 2).get('Terms', '').splitlines() if line.startswith('|')]
    result = []
    for cells in rows[2:]:  # Without the heading and the line below it.
        scene = re.search(r'\d+', cells[-1])
        result.append((cells[0], cells[1].lower() if len(cells) > 1 else '', scene and int(scene[0])))
    return result


def check_paper(parts, text, scenes):
    """Return problems of the contributions and terms: roles, and scenes that do not exist."""
    problems = []
    if 'On screen:' not in parts.get('Source', ''):
        problems.append('Source has no "On screen:": the video must name the paper')
    found = re.findall(r'^- `([\w.-]+)`(.*(?:\n[ \t]+.*)*)', parts.get('Contributions', ''), re.M)
    if not found:
        problems.append('Contributions needs lines such as "- `C1` (new) Name. Problem: ... Scenes: 01"')
    for name, body in found:
        if not re.match(r'\s*\((new|adapted|adopted)\)', body):
            problems.append(f'Contribution `{name}` must be (new), (adapted) or (adopted)')
        problems += [f'Contribution `{name}` has no "{f}:"' for f in ('Problem', 'Before', 'Proposes', 'Source', 'Scenes') if f'{f}:' not in body]
        used = [int(n) for n in re.findall(r'\d+', body.split('Scenes:')[1])] if 'Scenes:' in body else []
        problems += [f'Contribution `{name}` names scene {n:02}, which does not exist' for n in used if n not in scenes]
    listed = terms(text)
    if not any(role == 'essential' for _, role, _ in listed):
        problems.append('Terms needs at least one essential term')
    for term, role, scene in listed:
        if role not in ROLES:
            problems.append(f'Term "{term}" needs a role: {", ".join(ROLES)}')
        if scene is None and role != 'background':
            problems.append(f'Term "{term}" has no scene that shows it')
        elif scene is not None and scene not in scenes:
            problems.append(f'Term "{term}" names scene {scene:02}, which does not exist')
    return problems


def words(string):
    """Lower-case words without tags and punctuation, so that "Scaled Dot-Product" matches "scaled dot product"."""
    return ' '.join(re.findall(r'\w+', re.sub(r'<[^>]*>', '', string).lower()))


def strings(path):
    """Return (line, text) for the string constants that a scene could show: no docstrings, keys, or arguments of check_layout."""
    hidden, result = set(), []
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        inside = []
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            inside = [node.value]
        elif isinstance(node, ast.Subscript):
            inside = ast.walk(node.slice)
        elif isinstance(node, ast.Dict):
            inside = [k for k in node.keys if k]
        elif isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'check_layout':
            inside = ast.walk(node)
        hidden.update(id(n) for n in inside)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in hidden:
            result.append((node.lineno, node.value))
    return result


def coverage(text, folder):
    """Return one line for each term that a scene must show: where the code has its name. This does not prove that the viewer sees it."""
    scenes, shared = {}, []
    for path in sorted(folder.glob('*.py')):
        if path.name == 'visual.py':
            continue
        numbers = [int(n) for n in re.findall(r'^class Scene(\d+)', path.read_text(encoding='utf-8'), re.M)]
        for number in numbers:
            scenes.setdefault(number, []).append(path)
        if not numbers:
            shared.append(path)
    lines = []
    for term, role, scene in terms(text):
        if role == 'background' or scene is None:
            continue
        if scene not in scenes:
            lines.append(f'{term} (scene {scene:02}, {role}): the scene has no code')
            continue
        pattern = re.compile(rf'\b{re.escape(words(term))}s?\b')
        found = [f'{p.name}:{line}' for p in [*scenes[scene], *shared] for line, string in strings(p) if pattern.search(words(string))]
        lines.append(f'{term} (scene {scene:02}, {role}): ' + (f'in the text of {", ".join(found[:3])}' if found else 'not found in the text, so it is missing or composed of parts'))
    return lines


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

    taught, before, last, seen, numbers = set(), None, 0, set(), set()
    scenes = sections(parts.get('Scenes', ''), 3)
    stepwise = any(fields(body).get(f) for body in scenes.values() for f in STEPS)
    for title, body in scenes.items():
        match = re.match(r'Scene (\d+)', title)
        if not match:
            problems.append(f'Scene heading needs a number, such as "Scene 01: ...": {title}')
            continue
        scene, data = f'Scene {match[1]}', fields(body)
        if int(match[1]) <= last:
            problems.append(f'{scene} is not after the scene above it' + (', or its number is used twice' if int(match[1]) == last else ''))
        last = int(match[1])
        numbers.add(last)
        problems += [f'{scene} has no "{f}"' for f in FIELDS if not data.get(f)]
        if parts.get('Contributions') and not data.get('Paper'):  # A plan of an older version gets only one message for the missing part.
            problems.append(f'{scene} has no "Paper"')
        if stepwise:
            problems += [f'{scene} has no "{f}"' for f in STEPS if not data.get(f)]
            if data.get('Depth') and data['Depth'].split()[0] not in DEPTHS:
                problems.append(f'{scene} needs a depth: {", ".join(DEPTHS)}')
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
    if parts.get('Contributions') and parts.get('Terms'):
        problems += check_paper(parts, text, numbers)
    problems += [f'No scene teaches `{c}`' for c in concepts if c not in taught]
    problems += [f'No scene uses `{t}` of the visual vocabulary' for t in dict.fromkeys(things) if t not in seen]
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lesson', type=Path)
    parser.add_argument('--scenes', type=Path, help='directory of the scene code: list where it names each term')
    args = parser.parse_args(argv)
    try:
        text = args.lesson.read_text(encoding='utf-8')
        problems = check(text)
        named = coverage(text, args.scenes) if args.scenes else []
    except (OSError, SyntaxError) as e:
        parser.error(str(e))
    print('\n'.join(problems) if problems else 'The structure is complete. Now review the teaching, see references/teaching.md.')
    if named:
        print('\nTerms in the scene code. Look at a frame of each one, because code does not prove that the viewer sees it:', *named, sep='\n')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
