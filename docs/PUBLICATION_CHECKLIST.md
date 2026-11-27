# Publication checklist

- Obtain owner approval for repository access, publishing scope and licensing. No license is selected.
- Review the existing repository in a separate checkout with its history intact. This source directory has no Git metadata.
- Check the destination branch, remote, index and all accessible refs for secrets. Inspect history with output redaction. If a real secret is found, stop and coordinate revocation, rotation and history remediation before publishing.
- Stage reviewed files explicitly. Leave private runbooks, pinned verification scripts, connection details, environment files, backups and generated files out of the public change. Operational files are retained locally. Git ignore rules do not remove files already tracked.
- Review the complete staged diff and screenshots for private data. The [capture checklist](screenshots/README.md) applies to any future screenshots.
- Obtain explicit approval before committing or pushing, then before creating the tag and publishing the release. Preserve remote history and visibility.

Suggested commit: docs: prepare UniDrop v1.0.0 repository release

Suggested tag: v1.0.0. Suggested title: UniDrop v1.0.0 — Campus Parcel Management.
