from smart_recipe_inventory_manager.auth.service import (
    AuthError,
    User,
    authenticate,
    create_password_reset_token,
    get_user,
    register,
    reset_password,
)

authenticate_user = authenticate
get_user_by_id = get_user
register_user = register

__all__ = [
    "AuthError",
    "User",
    "authenticate",
    "authenticate_user",
    "create_password_reset_token",
    "get_user",
    "get_user_by_id",
    "register",
    "register_user",
    "reset_password",
]
