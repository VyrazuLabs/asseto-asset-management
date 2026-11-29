# Release Notes — v1.9.1

**Tag**: `v1.9.1`  
**Target Branch**: `main`  
**Date**: November 30, 2026  
**Title**: `v1.9.1 — svglib Security Patch`

---

## 🚀 Overview

Asseto **v1.9.1** is a patch release upgrading `svglib` in `requirements.txt` to remediate a high-severity Dependabot security vulnerability.

---

## 🛡️ Security Updates

* **Python Dependencies Vulnerability Updates**:
  * Upgraded `svglib` from `1.5.1` to `2.3.1` to address exponential resource consumption via nested `<use>` references in `svg2rlg` (Dependabot alert #308).

---

## 🗄️ Database Migrations & Commands

No new database migrations are introduced in this release.

### Post-Deployment Execution:
```bash
# 1. Update Python dependencies
pip install -r requirements.txt

# 2. Collect static files
python manage.py collectstatic --noinput
```

---

**Full Changelog**: https://github.com/VyrazuLabs/asseto-asset-management/compare/v1.9.0...v1.9.1
