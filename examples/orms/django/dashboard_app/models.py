"""Unmanaged models over the tables created by examples/demo_fastapi/seed.py."""
from django.db import models


class User(models.Model):
    name = models.CharField(max_length=120)

    class Meta:
        managed = False
        db_table = "users"


class Tag(models.Model):
    name = models.CharField(max_length=64)

    class Meta:
        managed = False
        db_table = "tags"


class Post(models.Model):
    author = models.ForeignKey(User, on_delete=models.DO_NOTHING, db_column="user_id")
    title = models.CharField(max_length=200)
    tags = models.ManyToManyField(Tag, through="PostTag")

    class Meta:
        managed = False
        db_table = "posts"


class PostTag(models.Model):
    pk = models.CompositePrimaryKey("post_id", "tag_id")
    post = models.ForeignKey(Post, on_delete=models.DO_NOTHING)
    tag = models.ForeignKey(Tag, on_delete=models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = "post_tags"


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.DO_NOTHING, related_name="comments")
    body = models.CharField(max_length=200)

    class Meta:
        managed = False
        db_table = "comments"
