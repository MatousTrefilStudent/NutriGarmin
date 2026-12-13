from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db import models, schemas
from db.database import get_db
from schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=422, detail="A valid email address is required")

    user = models.User(
        username=payload.username.strip(),
        email=email,
        hashed_password=hash_password(payload.password),
        role="user",
        age=payload.age,
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        bmr=10 * payload.weight_kg + 6.25 * payload.height_cm - 5 * payload.age + 5,
    )
    db.add(user)
    try:
        db.flush()
        access_token = _issue_access_token(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or username already exists",
        ) from exc
    except HTTPException:
        db.rollback()
        raise
    db.refresh(user)
    return TokenResponse(
        access_token=access_token,
        role=user.role,
        user=schemas.UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    identifier = payload.identifier.strip()
    query = db.query(models.User)
    if "@" in identifier:
        user = query.filter(models.User.email == identifier.lower()).one_or_none()
    else:
        user = query.filter(models.User.username == identifier).one_or_none()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenResponse(
        access_token=_issue_access_token(user),
        role=user.role,
        user=schemas.UserResponse.model_validate(user),
    )


@router.get("/me", response_model=schemas.UserResponse)
def get_me(
    current_user: models.User = Depends(get_current_user),
) -> schemas.UserResponse:
    return schemas.UserResponse.model_validate(current_user)


def _issue_access_token(user: models.User) -> str:
    try:
        return create_access_token(user)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="JWT signing is not configured",
        ) from exc
