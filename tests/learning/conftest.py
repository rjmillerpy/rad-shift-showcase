"""Shared fixtures for learning's tests: a reader and a post by someone else."""

import pytest


@pytest.fixture()
def reader(create_user, auth_header):
    user = create_user(username="reader")
    return user, auth_header("reader")


@pytest.fixture()
def author(create_user):
    return create_user(username="author")


@pytest.fixture()
def post(create_post, author):
    return create_post(
        author, text="They dug up the old parking lot because a stream runs under it."
    )
