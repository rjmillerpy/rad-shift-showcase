import bcrypt as _bcrypt
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    or_,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.auth import constants as auth_constants
from app.auth.constants import MAX_PASSWORD_BYTES
from app.common.db import Base

followers = Table(
    "followers",
    Base.metadata,
    Column("follower_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("followed_id", Integer, ForeignKey("users.id"), primary_key=True),
    # The key answers "whom does X follow"; this answers "who follows X" (counts).
    Index("ix_followers_followed_id", "followed_id"),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(80), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=False)
    email_verified = Column(Boolean, default=False, nullable=False)
    verification_token = Column(String(255), nullable=True)
    verification_token_expires = Column(Integer, nullable=True)
    bio = Column(Text, nullable=True)
    profile_picture_url = Column(String, nullable=True)
    algo_settings = Column(JSON, nullable=True)
    bubble_settings = Column(JSON, nullable=True)
    chronicle_settings = Column(JSON, nullable=True)
    agora_settings = Column(JSON, nullable=True)
    # The Soft Touch look the person chose (material and colour theme ids, see
    # app/profile/schema.Material and ColourTheme), saved so it follows them across
    # devices. None, or a missing key, means "follow the device".
    appearance_settings = Column(JSON, nullable=True)
    # Reading settings: the feed's stopping point and the reading view (see
    # app/profile/constants.DEFAULT_READING_SETTINGS). None means the defaults.
    reading_settings = Column(JSON, nullable=True)
    # Astrology feed mode: the sign the user chose to show, or None (a sign is
    # then picked at random from the username). Only the sign: a birthday
    # typed to work it out stays in the browser.
    zodiac_sign = Column(String(12), nullable=True)
    # Profile page editor (Phase 6): a banner image, a theme (colours and a
    # font name, validated by app/profile/schema.ProfileTheme, never CSS) and
    # up to eight Top Friends' user ids, in order. Ids no longer followed, or
    # of banned users, are skipped when the profile is read.
    banner_url = Column(String, nullable=True)
    profile_theme = Column(JSON, nullable=True)
    top_friend_ids = Column(JSON, nullable=True)
    # The profile canvas: the user's own HTML and CSS as written. Cleaned and
    # locked down each time it's shown (app/profile/canvas.py), never stored
    # cleaned, so a stricter cleaner applies to every canvas at once.
    profile_canvas_html = Column(Text, nullable=True)
    profile_canvas_css = Column(Text, nullable=True)
    # Dunk mode (opt-in): a dunk animation when you're ratioed or ratio
    # someone (app/posts/ratio.py), and the keys of the ones already shown.
    dunk_mode = Column(Boolean, default=False, nullable=False, server_default="false")
    dunks_seen = Column(JSON, nullable=True)
    # Links to the person's music (app/profile/music.py), as rebuilt URLs, and
    # the one track, album or playlist their profile plays.
    music_links = Column(JSON, nullable=True)
    profile_song = Column(String(500), nullable=True)
    # Asked at signup; set once (app/auth/age.py). Shown only as a range.
    birthdate = Column(Date, nullable=True)
    # Notification kinds this person turned off (app/notifications).
    notifications_off = Column(JSON, nullable=True)
    is_admin = Column(Boolean, default=False, nullable=False)
    # Run by a program, not a person (RadShift's generator accounts): labelled
    # on the profile and on every post (app/integrity).
    is_automated = Column(Boolean, default=False, nullable=False, server_default="false")
    # Permanently banned: takes two moderators (app/moderation).
    is_banned = Column(Boolean, default=False, nullable=False)
    # Suspended until then (one moderator, 7 days at most): they can read but
    # not act, and what they've posted stays up.
    suspended_until = Column(Integer, nullable=True)
    # Deleting an account (app/account): asked for at, and erased at. Erasing
    # empties this row; it stays so moderation records still point somewhere.
    deletion_requested_at = Column(Integer, nullable=True, index=True)
    deleted_at = Column(Integer, nullable=True)
    # Two-step sign-in (app/auth/two_step.py): the authenticator key, encrypted;
    # when it was turned on (None: off, or set up but not yet confirmed); and
    # the last code step used, so no code works twice.
    two_step_secret: Mapped[str | None] = mapped_column(String(200))
    two_step_on_at: Mapped[int | None] = mapped_column(Integer)
    two_step_last_step: Mapped[int | None] = mapped_column(Integer)

    posts = relationship("PostModel", back_populates="user", cascade="all, delete-orphan")
    followed = relationship(
        "User",
        secondary=followers,
        primaryjoin=(followers.c.follower_id == id),
        secondaryjoin=(followers.c.followed_id == id),
        backref="followers",
    )
    reposts = relationship("Repost", back_populates="user")

    @hybrid_property
    def is_hidden(self) -> bool:
        """Banned, leaving or gone: their profile, posts and messages aren't shown."""
        return bool(
            self.is_banned or self.deletion_requested_at is not None or self.deleted_at is not None
        )

    @property
    def can_admin(self) -> bool:
        """Admin powers need two-step sign-in on (app/auth/two_step.py)."""
        return bool(self.is_admin) and self.two_step_on_at is not None

    @property
    def is_leaving(self) -> bool:
        """Deleting their account: waiting out the 30 days, or already erased."""
        return self.deletion_requested_at is not None or self.deleted_at is not None

    @is_hidden.inplace.expression
    @classmethod
    def _is_hidden_expression(cls):  # type: ignore[no-untyped-def]
        return or_(
            cls.is_banned.is_(True),
            cls.deletion_requested_at.is_not(None),
            cls.deleted_at.is_not(None),
        )

    def set_password(self, password: str) -> None:
        encoded = password.encode("utf-8")
        if len(encoded) > MAX_PASSWORD_BYTES:
            # Signup validation rejects these first; this guards other callers
            # from silently hashing only a prefix of the password.
            raise ValueError(f"password longer than {MAX_PASSWORD_BYTES} bytes")
        self.password_hash = _bcrypt.hashpw(
            encoded, _bcrypt.gensalt(rounds=auth_constants.BCRYPT_ROUNDS)
        ).decode("utf-8")

    def check_password(self, password: str) -> bool:
        # Truncate exactly as bcrypt 4 did implicitly: accounts created before
        # the 72-byte limit was enforced were hashed from the first 72 bytes,
        # and bcrypt 5 raises on longer input instead of truncating.
        return _bcrypt.checkpw(
            password.encode("utf-8")[:MAX_PASSWORD_BYTES],
            self.password_hash.encode("utf-8"),
        )


class TwoStepBackupCode(Base):
    """A one-time code for signing in without the authenticator app. Only its hash is kept."""

    __tablename__ = "two_step_backup_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    used_at: Mapped[int | None] = mapped_column(Integer)


class UserSession(Base):
    """One sign-in on one device. Only a hash of its secret is kept."""

    __tablename__ = "user_sessions"
    # Tokens name their session by id, so a deleted id must never come back.
    # Postgres never reuses one; SQLite (the tests) does unless told not to.
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    device: Mapped[str] = mapped_column(String(auth_constants.MAX_DEVICE_LABEL_LEN))
    created_at: Mapped[int] = mapped_column(Integer)
    last_used_at: Mapped[int] = mapped_column(Integer)
    ended_at: Mapped[int | None] = mapped_column(Integer)


class AccountLink(Base):
    """A one-time link sent by email: a password reset, or a new address to confirm."""

    __tablename__ = "account_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    new_email: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    used_at: Mapped[int | None] = mapped_column(Integer)
