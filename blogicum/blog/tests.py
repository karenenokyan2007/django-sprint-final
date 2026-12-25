from datetime import timedelta
from http import HTTPStatus

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import PostForm
from .models import Category, Post


class PublicationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.author = user.objects.create_user(username='author')
        cls.reader = user.objects.create_user(username='reader')
        cls.category = Category.objects.create(title='Книги', slug='books')
        cls.post = Post.objects.create(
            author=cls.author, title='Обзор', text='Новая книга',
            category=cls.category, pub_date=timezone.now(),
        )
        cls.detail_url = reverse('blog:post_detail', args=(cls.post.pk,))
        cls.comment_url = reverse('blog:add_comment', args=(cls.post.pk,))

    def test_hidden_post_cannot_be_read_or_commented_on(self):
        self.client.force_login(self.reader)
        for reason in ('future', 'unpublished', 'hidden_category'):
            with self.subTest(reason=reason):
                self.post.pub_date = timezone.now()
                if reason == 'future':
                    self.post.pub_date += timedelta(days=1)
                self.post.is_published = reason != 'unpublished'
                self.category.is_published = reason != 'hidden_category'
                self.category.save()
                self.post.save()
                response = self.client.get(self.detail_url)
                self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                response = self.client.post(self.comment_url, {'text': 'Да'})
                self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)
                self.assertFalse(self.post.comments.exists())

    def test_author_sees_scheduled_post_before_publication(self):
        self.post.pub_date += timedelta(days=1)
        self.post.save()
        self.client.force_login(self.author)
        profile = reverse('blog:profile', args=(self.author.username,))
        self.assertIn(self.post, self.client.get(profile).context['page_obj'])
        self.assertContains(self.client.get(self.detail_url), self.post.text)

    def test_editable_fields(self):
        fields = PostForm().fields
        self.assertIn('is_published', fields)
        self.assertIn('pub_date', fields)
        self.assertNotIn('author', fields)
        self.assertNotIn('created_at', fields)

    def test_user_admin(self):
        user_admin = admin.site.get_model_admin(get_user_model())
        self.assertIsInstance(user_admin, UserAdmin)

    def test_author_controls_visibility_but_cannot_transfer_post(self):
        self.client.force_login(self.author)
        data = {
            'title': 'Исправлено',
            'text': self.post.text,
            'category': self.category.pk,
            'pub_date': self.post.pub_date.strftime('%Y-%m-%dT%H:%M'),
            'author': self.reader.pk,
        }
        edit_url = reverse('blog:edit_post', args=(self.post.pk,))
        for published in (False, True):
            with self.subTest(published=published):
                if published:
                    data['is_published'] = 'on'
                response = self.client.post(edit_url, data)
                self.assertRedirects(response, self.detail_url)
                self.post.refresh_from_db()
                self.assertEqual(self.post.author, self.author)
                self.assertEqual(self.post.is_published, published)
                self.assertEqual(self.post.title, data['title'])

    def test_invalid_comment_shows_errors(self):
        self.client.force_login(self.reader)
        response = self.client.post(self.comment_url, {'text': '   '})
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertIn('text', response.context['form'].errors)
        self.assertFalse(self.post.comments.exists())

    def test_comment_author_is_taken_from_session(self):
        self.client.force_login(self.reader)
        response = self.client.post(
            self.comment_url, {'text': 'Спасибо!', 'author': self.author.pk},
        )
        self.assertRedirects(response, self.detail_url)
        self.assertEqual(self.post.comments.get().author, self.reader)
