import pytest
from core.auth import (
    Role,
    ROLE_PERMISSIONS,
    TokenManager,
    UserManager,
    PermissionChecker,
    User,
)
from core.exceptions import AuthenticationError, AuthorizationError


class TestRoles:
    def test_role_values(self):
        assert Role.ADMIN.value == "admin"
        assert Role.REVIEWER.value == "reviewer"
        assert Role.VIEWER.value == "viewer"

    def test_admin_has_all_permissions(self):
        admin_perms = ROLE_PERMISSIONS[Role.ADMIN]
        assert "review:submit" in admin_perms
        assert "user:manage" in admin_perms
        assert "config:write" in admin_perms

    def test_reviewer_limited_permissions(self):
        reviewer_perms = ROLE_PERMISSIONS[Role.REVIEWER]
        assert "review:submit" in reviewer_perms
        assert "user:manage" not in reviewer_perms

    def test_viewer_read_only(self):
        viewer_perms = ROLE_PERMISSIONS[Role.VIEWER]
        assert "review:view" in viewer_perms
        assert "review:submit" not in viewer_perms


class TestTokenManager:
    def test_create_and_verify_token(self):
        manager = TokenManager(secret_key="test-secret")
        user = User(id="u1", username="test", email="test@test.com", role=Role.VIEWER)
        token = manager.create_token(user)
        assert isinstance(token, str)
        assert len(token) > 0

        payload = manager.verify_token(token)
        assert payload is not None
        assert payload.user_id == "u1"
        assert payload.username == "test"
        assert payload.role == "viewer"

    def test_verify_invalid_token(self):
        manager = TokenManager(secret_key="test-secret")
        assert manager.verify_token("invalid.token.value") is None

    def test_verify_malformed_token(self):
        manager = TokenManager(secret_key="test-secret")
        assert manager.verify_token("not-a-token") is None

    def test_different_secrets_incompatible(self):
        manager1 = TokenManager(secret_key="secret1")
        manager2 = TokenManager(secret_key="secret2")
        user = User(id="u1", username="test", email="t@t.com", role=Role.VIEWER)
        token = manager1.create_token(user)
        assert manager2.verify_token(token) is None

    def test_token_contains_role(self):
        manager = TokenManager(secret_key="test-secret")
        user = User(id="u1", username="admin", email="a@a.com", role=Role.ADMIN)
        token = manager.create_token(user)
        payload = manager.verify_token(token)
        assert payload.role == "admin"


class TestUserManager:
    def test_create_user(self):
        manager = UserManager()
        user = manager.create_user("alice", "alice@test.com", Role.REVIEWER)
        assert user.username == "alice"
        assert user.email == "alice@test.com"
        assert user.role == Role.REVIEWER
        assert user.is_active is True

    def test_get_user(self):
        manager = UserManager()
        user = manager.create_user("bob", "bob@test.com")
        retrieved = manager.get_user(user.id)
        assert retrieved is not None
        assert retrieved.username == "bob"

    def test_get_nonexistent_user(self):
        manager = UserManager()
        assert manager.get_user("nonexistent") is None

    def test_get_user_by_username(self):
        manager = UserManager()
        manager.create_user("charlie", "c@test.com")
        found = manager.get_user_by_username("charlie")
        assert found is not None
        assert found.email == "c@test.com"

    def test_generate_and_verify_api_key(self):
        manager = UserManager()
        user = manager.create_user("dave", "d@test.com")
        api_key = manager.generate_api_key(user.id)
        assert api_key.startswith("cr_")

        verified = manager.verify_api_key(api_key)
        assert verified is not None
        assert verified.id == user.id

    def test_verify_invalid_api_key(self):
        manager = UserManager()
        assert manager.verify_api_key("cr_invalid_key") is None

    def test_update_role(self):
        manager = UserManager()
        user = manager.create_user("eve", "e@test.com", Role.VIEWER)
        manager.update_role(user.id, Role.ADMIN)
        assert manager.get_user(user.id).role == Role.ADMIN

    def test_update_role_nonexistent_user(self):
        manager = UserManager()
        with pytest.raises(AuthenticationError):
            manager.update_role("no_such_user", Role.ADMIN)

    def test_deactivate_user(self):
        manager = UserManager()
        user = manager.create_user("frank", "f@test.com")
        api_key = manager.generate_api_key(user.id)
        manager.deactivate_user(user.id)
        assert manager.get_user(user.id).is_active is False
        assert manager.verify_api_key(api_key) is None

    def test_list_users(self):
        manager = UserManager()
        manager.create_user("u1", "u1@test.com")
        manager.create_user("u2", "u2@test.com")
        users = manager.list_users()
        assert len(users) == 2

    def test_list_users_excludes_inactive(self):
        manager = UserManager()
        user = manager.create_user("u3", "u3@test.com")
        manager.deactivate_user(user.id)
        users = manager.list_users()
        assert len(users) == 0


class TestPermissionChecker:
    def test_admin_has_manage_permission(self):
        user = User(id="1", username="admin", email="a@a.com", role=Role.ADMIN)
        assert PermissionChecker.has_permission(user, "user:manage") is True

    def test_viewer_lacks_submit_permission(self):
        user = User(id="2", username="viewer", email="v@v.com", role=Role.VIEWER)
        assert PermissionChecker.has_permission(user, "review:submit") is False

    def test_inactive_user_no_permissions(self):
        user = User(id="3", username="gone", email="g@g.com", role=Role.ADMIN, is_active=False)
        assert PermissionChecker.has_permission(user, "review:view") is False

    def test_require_permission_raises_forbidden(self):
        user = User(id="4", username="viewer", email="v@v.com", role=Role.VIEWER)
        with pytest.raises(AuthorizationError):
            PermissionChecker.require_permission(user, "config:write")

    def test_require_permission_passes(self):
        user = User(id="5", username="admin", email="a@a.com", role=Role.ADMIN)
        PermissionChecker.require_permission(user, "config:write")
