# Ported from R3V internal/manifest/manifest_test.go (the tree tests), plus
# Go's own trees from the golden file.
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from abletoncommit.store.manifest import FileEntry
from abletoncommit.store.tree import TreeEntry, build_trees, encode_tree, flatten, parse_tree

from ...conftest import hash_of


def getter(trees):
    return lambda h: parse_tree(h, trees[h])


def test_trees_round_trip():
    files = [
        FileEntry("a.b", hash_of("1"), 1),
        FileEntry("a/c", hash_of("2"), 2),
        FileEntry("Assets/My Scene.unity", hash_of("3"), 3),
        FileEntry("Assets/Art/x.png", hash_of("4"), 4),
        FileEntry("top.txt", hash_of("5"), 0),
    ]
    root, trees = build_trees(files)
    assert len(trees) == 4  # top, a, Assets, Assets/Art
    got = flatten(root, getter(trees))
    assert got == sorted(files, key=lambda f: f.path)
    # Same files, same trees: unchanged folders keep their hash.
    files[0] = FileEntry("a.b", hash_of("changed"), 1)
    root2, trees2 = build_trees(files)
    assert root2 != root, "a change must change the top tree"
    assert sum(1 for h in trees2 if h in trees) == 3  # a/, Assets/ and Assets/Art/ stay
    with pytest.raises(ValueError):
        build_trees([FileEntry("bad\nname", hash_of("x"), 0)])
    empty, trees3 = build_trees([])
    assert flatten(empty, getter(trees3)) == []


def test_parse_tree_rejects_bad_input():
    good = encode_tree([TreeEntry("x", False, hash_of("x"), 1)])
    with pytest.raises(ValueError):
        parse_tree(hash_of("other"), good)
    for bad in ("f abc 1 x\n", f"f {hash_of('x')} -1 x\n", f"d {hash_of('x')} a/b\n",
                f"q {hash_of('x')} x\n", f"f {hash_of('x')} 1 x", f"f {hash_of('x')} 1x x\n",
                f"d {hash_of('x')} \n"):
        with pytest.raises(ValueError):
            parse_tree(hash_of(bad), bad.encode())


def test_names_with_spaces_and_plus_size():
    data = f"f {hash_of('x')} +3 my file.wav\n".encode()
    assert parse_tree(hash_of(data), data) == [TreeEntry("my file.wav", False, hash_of("x"), 3)]


def test_visit_sees_every_tree():
    root, trees = build_trees([FileEntry("a/b/c", hash_of("1"), 1), FileEntry("d", hash_of("2"), 2)])
    seen = []
    flatten(root, getter(trees), seen.append)
    assert sorted(seen) == sorted(trees)


def test_go_trees(formats):
    """The same files make Go's trees, byte for byte."""
    tc = formats["tree"]
    files = [FileEntry(**f) for f in tc["files"]]
    root, trees = build_trees(files)
    assert root == tc["root"]
    assert {h: d.decode() for h, d in trees.items()} == tc["trees"]
    assert flatten(root, getter(trees)) == sorted(files, key=lambda f: f.path.encode())


name = st.text(st.characters(blacklist_characters="/\n\r", blacklist_categories=("Cs",)), min_size=1, max_size=8)


@settings(max_examples=200, deadline=None)
@given(st.dictionaries(st.lists(name, min_size=1, max_size=3).map("/".join), st.integers(0, 10**12), max_size=20))
def test_build_flatten_round_trip(paths):
    # A path can't be both a file and a folder.
    keep = {p: n for p, n in paths.items() if not any(q.startswith(p + "/") for q in paths)}
    files = [FileEntry(p, hash_of(p), n) for p, n in keep.items()]
    root, trees = build_trees(files)
    assert flatten(root, getter(trees)) == sorted(files, key=lambda f: f.path.encode())
