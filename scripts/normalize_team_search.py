import json
from pathlib import Path
from collections import defaultdict

MAX_RESULTS = 10
MAX_CHARS = 1400


def normalize(index):
    teams = index['teams']
    lookup = index['lookup']
    exact = {k.lower(): k for k in teams}
    assert len(exact) == len(teams), 'Case-insensitive team ID collision'
    candidates = defaultdict(set)
    for alias, entry in lookup.items():
        candidates[alias].update(k for k in entry.get('keys', []) + entry.get('all_keys', []) if k in teams)
    def forms(s):
        s = s.strip().lower()
        return {s, s.replace(' ', '_')}
    for k, t in teams.items():
        for value in (t['name'], t['id'], f"{t['name']} {t['season']}", k):
            for a in forms(value):
                candidates[a].add(k)
    def rank(k):
        return (-int(teams[k]['season']), teams[k]['name'].lower(), k)
    def line(k):
        t = teams[k]
        return f"{t['name']} ({t['league']}, {t['season']}) — `!stats {k}`"
    result = {}
    for alias, pool in candidates.items():
        if alias in exact:
            pool = {exact[alias]}
        if not pool:
            continue
        all_keys = sorted(pool, key=rank)
        identities = {}
        for k in all_keys:
            t = teams[k]
            # Keep different leagues, IDs and named identities separate.
            identity = (t['league'], t['id'], t['name'].strip().lower())
            identities.setdefault(identity, k)
        representatives = list(identities.values())
        shown = representatives[:MAX_RESULTS]
        while True:
            choices = '\n'.join(map(line, shown))
            if len(shown) < len(representatives):
                choices += f"\nShowing {len(shown)} of {len(representatives)} identities. Enter a team name and season or full ID."
            if len(choices.encode('utf-16-le'))//2 <= MAX_CHARS:
                break
            assert len(shown) > 2, f'Unexpectedly long team labels for {alias}'
            shown.pop()
        entry = {'count': len(shown), 'keys': shown, 'choices': choices}
        if len(all_keys) > len(shown):
            entry['all_keys'] = all_keys
        if len(representatives) > len(shown):
            entry['match_count'] = len(representatives)
        result[alias] = entry
    index['lookup'] = result
    for k in teams:
        assert result[k.lower()]['keys'] == [k], k
    assert all(1 <= e['count'] == len(e['keys']) <= MAX_RESULTS and len(e['choices'].encode('utf-16-le'))//2 <= MAX_CHARS for e in result.values())
    return index


if __name__ == '__main__':
    path = Path('catalogs/team_index.json')
    index = json.loads(path.read_text(encoding='utf-8'))
    count = len(index['teams'])
    normalized = normalize(index)
    assert len(normalized['teams']) == count
    # A second pass must yield exactly the same data.
    import copy
    assert normalize(copy.deepcopy(normalized)) == normalized
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(f"Validated {count} team seasons and {len(normalized['lookup'])} search aliases.")
