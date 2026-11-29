"""Offline structural safety audit; does not replace official GenVM lint or review."""
import ast
import pathlib
import sys
from hashlib import sha256

p=pathlib.Path(sys.argv[1])
s=p.read_text(encoding="utf-8")
tree=ast.parse(s,p.as_posix())
assert s.startswith('# { "Depends": "py-genlayer:'),"Missing version-pinned GenVM header"
classes=[x for x in tree.body if isinstance(x,ast.ClassDef)]
assert len(classes)==1 and any(isinstance(b,ast.Attribute) and b.attr=='Contract' for b in classes[0].bases)
forbidden={'os','subprocess','random','time','socket','requests','urllib','http','pathlib','secrets','pickle','eval','exec'}
for node in ast.walk(tree):
    if isinstance(node,ast.Import):
        assert all(alias.name.split('.')[0] not in forbidden for alias in node.names),"Forbidden import"
    elif isinstance(node,ast.ImportFrom):
        assert node.module is not None and node.module.split('.')[0] not in forbidden,"Forbidden import"
    elif isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
        assert node.func.id not in ('eval','exec','compile','__import__'),"Dynamic code forbidden"
    elif isinstance(node,ast.FunctionDef):
        if node.name in ('leader_fn','validator_fn'):
            assert not node.decorator_list,"Nondet functions must not be public"
assert 'run_nondet_unsafe' in s and 'exec_prompt' in s,"No bounded validator comparison"
assert '@gl.public.write' in s and '@gl.public.view' in s,"Missing contract entrypoints"
assert '.transfer(' not in s and 'send_message(' not in s,"Unexpected transfer/message"
print('STATIC_AUDIT_OK',classes[0].name,'source_sha256',sha256(s.encode()).hexdigest())
