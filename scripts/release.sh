#!/bin/bash
# make release: publica a versão do pyproject.toml como a tag vX.Y.Z, a partir da main em dia com o GitHub.
# A lib não tem deploy: a tag é a release, com as notas do CHANGES.rst, e as APIs fixam @vX.Y.Z no pyproject delas.
set -euo pipefail

VERSION="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
TAG="v$VERSION"

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ "$BRANCH" != "main" ]; then
    echo "❌ O release sai da main (você está em $BRANCH)."
    exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "❌ Há mudanças não commitadas: a tag apontaria para outra coisa."
    exit 1
fi
git fetch --quiet --tags origin main
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
    echo "❌ A sua main está diferente da origin/main. Dê pull ou push antes."
    exit 1
fi
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
    echo "❌ A tag $TAG já existe. Suba a versão no pyproject.toml."
    exit 1
fi
if ! ./scripts/release-notes.sh "$VERSION" >/dev/null; then
    echo "❌ O CHANGES.rst não tem a seção $VERSION. Descreva o que muda antes de publicar."
    exit 1
fi

echo "🧪 Validando antes de publicar: uma lib quebrada quebra as duas APIs..."
make --no-print-directory test
# no-commit-to-branch refuses anything on main, and the release comes from main by design
SKIP=no-commit-to-branch uv run pre-commit run -a

{ echo "Release $TAG"; echo; ./scripts/release-notes.sh "$VERSION"; } | git tag -a "$TAG" -F -
git push --quiet origin "$TAG"
echo "🚀 $TAG publicada. Para as APIs usarem, troque a tag no pyproject delas:"
echo "   gotrackin-commons[...] @ git+https://github.com/mamazinho/datalab-commons.git@$TAG"
echo "   e rode: uv lock --upgrade-package gotrackin-commons && uv sync"
