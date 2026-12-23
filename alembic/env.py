import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

import app.amble.content.models  # noqa
import app.generators.models  # noqa
import app.groups.models  # noqa
import app.integrity.models  # noqa
import app.moderation.models  # noqa
import app.widgets.models  # noqa
from app.admin.models import AdminAction, CustomGraph, Report  # noqa
from app.amble.avatar.models import AmbleAvatar  # noqa
from app.auth.models import User, followers  # noqa
from app.blocks.models import Block  # noqa
from app.blog.models import BlogPost, BlogView  # noqa
from app.common.db import Base
from app.community_notes.models import CommunityNote, NoteRating  # noqa
from app.dm.models import DmConversation, DmDevice, DmKeyBackup, DmMessage  # noqa
from app.engagement.models import PostTrending, ProcessedPostEvent  # noqa
from app.learning.group_models import (  # noqa
    Board,
    BoardPin,
    BoardString,
    GroupMonth,
    MonthBit,
    MonthJoin,
    MonthSuggestion,
    PinEdit,
    SuggestionVote,
)
from app.learning.models import Call, LearningSettings, RecallAnswer, RecallCard  # noqa
from app.learning.picks_models import OtherSideShown, PickLike, PickSettings, PickShown  # noqa
from app.notifications.models import Notification  # noqa
from app.posts.models import (  # noqa
    PostLaugh,
    PostLike,
    PostModel,
    PostSave,
    PostShare,
    Repost,
    Slop,
)
from app.ratelimit.models import RateLimitWindow  # noqa
from app.stories.models import Story, StoryView  # noqa
from app.web_analytics.models import AnalyticsEvent, VisitorSalt  # noqa

load_dotenv()

DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASSWORD")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME")

# Driver named explicitly (see app/common/config.py).
DATABASE_URL = f"postgresql+psycopg2://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

config = context.config

config.set_main_option("sqlalchemy.url", DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
print("Tables seen by Alembic:", target_metadata.tables.keys())


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = create_engine(DATABASE_URL, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
