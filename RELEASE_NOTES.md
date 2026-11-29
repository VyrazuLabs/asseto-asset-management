# Release Notes — v1.9.0

**Tag**: `v1.9.0`  
**Target Branch**: `main`  
**Date**: November 30, 2026  
**Title**: `v1.9.0 — Pluggable SMS Extension, Ticket Notifications & Performance Optimizations`

---

## 🚀 Overview

Asseto **v1.9.0** introduces a pluggable SMS extension for support ticket notifications, in-app notifications on ticket creation, bulk asset CSV export, ticket document uploads, query optimizations for large asset datasets, client portal authentication and branding improvements, and security hardening.

---

## ✨ What's New

* **Pluggable SMS Extension (PR #287)**:
  * Provider-agnostic SMS service with per-organization credentials, retry handling, credential validation, and `SMSLog` attempt tracking.
  * Dynamic SMS integration configuration UI and automated SMS notifications on support ticket creation.
* **In-App Support Ticket Notifications (PR #291)**:
  * Notifies ticket creators and assigned technicians on support ticket creation.
  * Fixed notification click redirection, view button behavior, and aligned notification list/alert UIs.
* **Asset Bulk CSV Export & Ticket Document Upload (PR #281)**:
  * Added bulk CSV export for assets and document upload support on support ticket detail pages.
* **Performance & Organization Scoping (PR #283)**:
  * Optimized queries for large asset datasets, added composite indexes on `Asset` and `Audit`, and enforced organization-level scoping in assets and audit logs.
* **Client Portal Auth & Branding (PR #286)**:
  * Integrated Gmail SMTP for OTP delivery, added OTP attempt tracking, strengthened session security, and enabled dynamic organization branding.

---

## 🛡️ Security Updates

* **CSV Injection & Attachment Hardening**: Remediated CSV injection risks in asset/ticket exports, hardened ticket attachment handling, and switched ticket attachment deletion to POST forms.
* **Python Dependencies Vulnerability Updates (PR #289)**:
  * Upgraded `msgpack` to `1.2.3`
  * Upgraded `pypdf` to `6.21.4`
  * Upgraded `pyasn1` to `0.6.5`

---

## 🗄️ Database Migrations & Commands

This release includes new database migrations across `assets`, `audit`, `client_portal`, and `configurations`:
* `assets/migrations/0035_asset_asset_org_created_idx_and_more.py`
* `audit/migrations/0002_audit_audit_asset_created_idx.py`
* `client_portal/migrations/0002_clientportalotp_attempts.py`
* `configurations/migrations/0012_smslog_smsconfiguration.py`
* `configurations/migrations/0013_update_sms_extension_description.py`

### Post-Deployment Execution:
```bash
# 1. Update Python dependencies
pip install -r requirements.txt

# 2. Apply database migrations
python manage.py migrate

# 3. Collect static files
python manage.py collectstatic --noinput
```

---

**Full Changelog**: https://github.com/VyrazuLabs/asseto-asset-management/compare/v1.8.4...v1.9.0
