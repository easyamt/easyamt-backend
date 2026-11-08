"""Fitness check for the SAD's dependency direction and infrastructure boundary."""
import ast
from pathlib import Path


def test_layer_boundaries_and_external_adapters():
    root = Path(__file__).resolve().parents[2] / 'app'
    external = {'sqlalchemy', 'psycopg', 'jwt', 'fitz', 'pymupdf', 'google'}
    for path in root.rglob('*.py'):
        relative = path.relative_to(root)
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            imports = [node.module or ''] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names] if isinstance(node, ast.Import) else []
            for module in imports:
                if module.split('.')[0] in external:
                    assert relative.parts[0] == 'infrastructure', f'{relative}: adapter import {module}'
                if module == 'networkx' or module.startswith('networkx.'):
                    assert relative.as_posix() == 'domain/task_planner.py'
                if relative.parts[0] == 'domain' and module.startswith('app.'):
                    assert module.startswith('app.domain.'), f'{relative}: domain depends on {module}'
                if relative.parts[0] == 'application' and module.startswith('app.'):
                    assert module.startswith(('app.domain.', 'app.application.')), f'{relative}: application depends on {module}'
                if relative.parts[0] == 'api' and module.startswith('app.infrastructure.'):
                    raise AssertionError(f'{relative}: adapters must be wired in the composition root')
