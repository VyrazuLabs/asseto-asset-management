# Release Notes — v1.10.0

**Tag**: `v1.10.0`  
**Target Branch**: `main`  
**Date**: December 9, 2026  
**Title**: `v1.10.0 — Footer Version Display & filelock Security Update`

---

## 🚀 Overview

Asseto **v1.10.0** introduces dynamic release version display in the application footer powered by a root `VERSION` file, alongside a security dependency upgrade for `filelock` in `requirements.txt`.

---

## ✨ What's New

* **Footer Release Version Display (PR #294)**:
  * Added a root `VERSION` file as the single source of truth for the application version (`APP_VERSION` in `AssetManagement/settings.py`).
  * Added `app_version` context processor (`configurations/context_processors.py`) to expose `app_version` to all templates.
  * Updated `templates/commons/footer.html` to display `v{{ app_version }}` in the footer.
  * Updated `RELEASING.md` to include bumping `VERSION` in the pre-release checklist.

---

## 🛡️ Security Updates

* **Python Dependencies Vulnerability Updates**:
  * Upgraded `filelock` from `4.2.1` to `4.4.1` in `requirements.txt` to remediate open Dependabot security advisories.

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

**Full Changelog**: https://github.com/VyrazuLabs/asseto-asset-management/compare/v1.9.1...v1.10.0
