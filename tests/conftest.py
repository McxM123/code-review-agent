import os
import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-testing-only")
os.environ.setdefault("HOST", "127.0.0.1")
os.environ.setdefault("PORT", "8000")


@pytest.fixture(autouse=True)
def _ensure_db():
    from database.models import init_db
    init_db()


@pytest.fixture
def sample_python_code():
    return '''
import os
import hashlib

password = "supersecret123"

def get_user(user_id):
    query = "SELECT * FROM users WHERE id = " + user_id
    cursor.execute(query)
    return cursor.fetchone()

def run_command(cmd):
    os.system(cmd)

def render_html(user_input):
    element.innerHTML = user_input

class Calculator:
    def compute(self, data):
        result = 0
        for i in data:
            for j in data:
                if i == j:
                    result += i
        return result

    def process(self, items):
        output = ""
        for item in items:
            output += str(item)
        return output

    def handle_error(self):
        try:
            do_something()
        except:
            pass
'''


@pytest.fixture
def sample_diff():
    return """diff --git a/src/app.py b/src/app.py
index abc1234..def5678 100644
--- a/src/app.py
+++ b/src/app.py
@@ -10,6 +10,12 @@ import os
 
 def hello():
     print("hello")
+    user_input = request.args.get("name")
+    query = "SELECT * FROM users WHERE name = " + user_input
+    cursor.execute(query)
+    result = cursor.fetchone()
+    os.system("echo " + user_input)
+    return render_template("hello.html", name=user_input)
 
 def goodbye():
     print("goodbye")
diff --git a/src/utils.py b/src/utils.py
new file mode 100644
--- /dev/null
+++ b/src/utils.py
@@ -0,0 +1,5 @@
+import hashlib
+
+def hash_password(password):
+    return hashlib.md5(password.encode()).hexdigest()
+
"""


@pytest.fixture
def sample_security_code():
    return '''
password = "hardcoded_password_123"
api_key = "sk-1234567890abcdef"

query = "SELECT * FROM users WHERE id = " + user_id

os.system("rm -rf /")

eval(user_input)

element.innerHTML = untrusted_data
'''


@pytest.fixture
def sample_clean_code():
    return '''
import os
from typing import List

def greet(name: str) -> str:
    return f"Hello, {name}!"

def calculate_sum(numbers: List[int]) -> int:
    return sum(numbers)

class Config:
    def __init__(self, name: str, value: str):
        self.name = name
        self.value = value
'''
