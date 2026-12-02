> Note: the two baseline entries below are from the v1 baseline (prompt bug) and are superseded; the single-agent entries remain valid.

# Spot-check: 5 failure labels

For each run, read the evidence and write **agree** or **disagree (should be X)** in `docs/diagnosis.md` section 5.
Label rules are in `docs/diagnosis.md` section 3. Full traces: `results/pilot/<system>/400000/<issue>/trace.jsonl`.

## baseline / django__django-16100  →  label `architect_used_budget`

**Issue (first 300 chars):** Add transaction handling to Changelist list_editable processing.
Description
	
It seems that changelist_view in Django admin is missing a transaction. Since the view may change data in database, it should be wrapped in a transaction to prevent unexpected states in case of errors....

- Reference fix changes: `django/contrib/admin/options.py`
- Run stopped by: `token_budget` after 40 LLM calls, 397,517 tokens; tokens by role: {'architect': 397517}
- Submitted patch touches: `nothing`
- Roles that ran: ['architect']

Last 8 actions:
```
[architect] run_command {"command": "python tests/runtests.py --settings=test_sqlite --parallel 1 admin_changelist.tests.ChangeListTests.test_save_new"}
[architect] search {"pattern": "def test_.*load", "path": "tests/admin_changelist/tests.py"}
[architect] search {"pattern": "def test_.*editable", "path": "tests/admin_changelist/tests.py"}
[architect] read_file {"start_line": "385", "path": "tests/admin_changelist/tests.py"}
[architect] read_file {"start_line": "1148", "path": "tests/admin_changelist/tests.py"}
[architect] run_command {"command": "./tests/runtests.py --settings=test_sqlite --parallel 1 admin_changelist.tests.ChangeListTests.test_changelist_view_list_editable_changed
[architect] run_command {"command": "python -c \"\nimport os, sys\nsys.path.insert(0, '.')\nos.environ['DJANGO_SETTINGS_MODULE'] = 'tests.test_sqlite'\nimport django\nfrom dj
[architect] run_command {"command": "python -c \"\nimport sys\nsys.path.insert(0, '.')\nfrom tests.runtests import run_tests\nrun_tests(['admin_changelist'], verbosity=1, int
```

## baseline / django__django-13344  →  label `architect_used_budget`

**Issue (first 300 chars):** Coroutine passed to the first middleware's process_response() instead of HttpResponse.
Description
	
Like the title says, using ASGI (+ uvicorn in my case), the first middleware (according to the list in settings.py) receives a coroutine as its response parameter, while all other middlewares down th...

- Reference fix changes: `django/contrib/sessions/middleware.py, django/middleware/cache.py, django/middleware/security.py`
- Run stopped by: `token_budget` after 40 LLM calls, 405,200 tokens; tokens by role: {'architect': 405200}
- Submitted patch touches: `nothing`
- Roles that ran: ['architect']

Last 8 actions:
```
[architect] search {"path": "django/contrib/sessions/middleware.py", "pattern": "def __init__"}
[architect] search {"path": "django/middleware", "pattern": "def __init__"}
[architect] search {"pattern": "def __init__\\(self, get_response", "path": "django/contrib"}
[architect] run_command {"command": "git log -S _async_check -p -1"}
[architect] read_file {"path": "django/contrib/redirects/middleware.py", "start_line": "1"}
[architect] read_file {"start_line": "50", "path": "django/middleware/cache.py"}
[architect] read_file {"path": "django/middleware/cache.py", "start_line": "125"}
[architect] run_command {"command": "python3 -c \"\nfrom django.middleware.gzip import GZipMiddleware\nfrom django.middleware.locale import LocaleMiddleware\nprint(hasattr(GZ
```

## single / django__django-13809  →  label `wrong_fix`

**Issue (first 300 chars):** Add --skip-checks option to the runserver command.
Description
	
Rationale:
It would be consistent with other management commands performing system checks
It would help people like me who would rather have checks enabled exclusively in CI/CD than wait 15-20 seconds for each project reload during dev...

- Reference fix changes: `django/core/management/commands/runserver.py`
- Run stopped by: `token_budget` after 45 LLM calls, 398,397 tokens; tokens by role: {'single': 398397}
- Submitted patch touches: `django/core/management/commands/runserver.py`
- Official tests: 1 target test(s) still failing, 0 regression(s)
- Roles that ran: ['single']

Last 8 actions:
```
[single] run_command {"command": "git grep -n \"skip-checks\" docs/"}
[single] run_command {"command": "sed -n '248,258p' docs/releases/3.0.txt"}
[single] run_command {"command": "sed -n '1835,1850p' docs/ref/django-admin.txt"}
[single] run_command {"command": "git grep \"call_command.*runserver\" tests/"}
[single] run_command {"command": "git grep \"runserver\" tests/"}
[single] read_file {"path": "tests/admin_scripts/tests.py", "start_line": "1240"}
[single] read_file {"path": "django/core/management/commands/runserver.py", "start_line": "50"}
[single] edit_file {"path": "django/core/management/commands/runserver.py", "old_text": "        parser.add_argument(\n            '--noreload', action='store_false', de
```
Patch (first 25 lines):
```diff
diff --git a/django/core/management/commands/runserver.py b/django/core/management/commands/runserver.py
index d9fb088350..40440d9203 100644
--- a/django/core/management/commands/runserver.py
+++ b/django/core/management/commands/runserver.py
@@ -51,6 +51,10 @@ class Command(BaseCommand):
             '--noreload', action='store_false', dest='use_reloader',
             help='Tells Django to NOT use the auto-reloader.',
         )
+        parser.add_argument(
+            '--skip-checks', action='store_true',
+            help='Skip system checks.',
+        )
 
     def execute(self, *args, **options):
         if options['no_color']:
```

## single / django__django-16631  →  label `incomplete_fix`

**Issue (first 300 chars):** SECRET_KEY_FALLBACKS is not used for sessions
Description
	
I recently rotated my secret key, made the old one available in SECRET_KEY_FALLBACKS and I'm pretty sure everyone on our site is logged out now.
I think the docs for ​SECRET_KEY_FALLBACKS may be incorrect when stating the following:
In orde...

- Reference fix changes: `django/contrib/auth/__init__.py, django/contrib/auth/base_user.py`
- Run stopped by: `token_budget` after 39 LLM calls, 397,110 tokens; tokens by role: {'single': 397110}
- Submitted patch touches: `django/contrib/auth/base_user.py`
- Official tests: 1 target test(s) still failing, 0 regression(s)
- Roles that ran: ['single']

Last 8 actions:
```
[single] read_file {"path": "tests/auth_tests/test_tokens.py", "start_line": "150"}
[single] run_command {"command": "git grep -n -A 20 \"get_session_auth_hash\" docs/topics/auth/customizing.txt"}
[single] read_file {"start_line": "1", "path": "django/__init__.py"}
[single] search {"pattern": "HASH_SESSION_KEY", "path": "django"}
[single] read_file {"start_line": "100", "path": "django/contrib/auth/__init__.py"}
[single] read_file {"path": "docs/topics/auth/customizing.txt", "start_line": "230"}
[single] read_file {"path": "docs/topics/auth/customizing.txt", "start_line": "540"}
[single] edit_file {"old_text": "from django.contrib.auth import password_validation", "path": "django/contrib/auth/base_user.py", "new_text": "from django.conf import s
```
Patch (first 25 lines):
```diff
diff --git a/django/contrib/auth/base_user.py b/django/contrib/auth/base_user.py
index 5ee30bf59c..75b38550ce 100644
--- a/django/contrib/auth/base_user.py
+++ b/django/contrib/auth/base_user.py
@@ -5,6 +5,7 @@ not in INSTALLED_APPS.
 import unicodedata
 import warnings
 
+from django.conf import settings
 from django.contrib.auth import password_validation
 from django.contrib.auth.hashers import (
     check_password,
```

## single / django__django-16454  →  label `no_source_edit`

**Issue (first 300 chars):** Management command subparsers don’t retain error formatting
Description
	
Django management commands use a subclass of argparse.ArgumentParser, CommandParser, that takes some extra arguments to improve error formatting. These arguments are not copied into subparsers, created via CommandParser.add_su...

- Reference fix changes: `django/core/management/base.py`
- Run stopped by: `token_budget` after 32 LLM calls, 406,910 tokens; tokens by role: {'single': 406910}
- Submitted patch touches: `nothing`
- Roles that ran: ['single']

Last 8 actions:
```
[single] run_command {"command": "git log -L :CommandParser:django/core/management/base.py"}
[single] run_command {"command": "git log --all --grep=\"add_subparsers\""}
[single] run_command {"command": "git log -S \"subparsers\" django/core/management/base.py"}
[single] search {"pattern": "subparser", "path": "tests/user_commands/"}
[single] run_command {"command": "python3 -c \"import argparse\nparser = argparse.ArgumentParser()\nsubparsers = parser.add_subparsers()\nprint(type(subparsers))\nprint(ty
[single] run_command {"command": "python3 -c \"import argparse\nclass MySubParsersAction(argparse._SubParsersAction):\n    pass\np = argparse.ArgumentParser()\np.register(
[single] run_command {"command": "python3 -c \"import argparse, inspect\nprint(inspect.signature(argparse._SubParsersAction.add_parser))\n\""}
[single] run_command {"command": "./tests/runtests.py --settings=test_sqlite --parallel 1 user_commands"}
```
