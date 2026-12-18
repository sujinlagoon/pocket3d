from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.catalog.models import Category, Product
from apps.storefront.seo import SITEMAP_CACHE_KEY

from .models import BusinessSettings, CmsPage

PUBLIC_SETTINGS_CACHE_KEY = "pocket3d:site:public_business_settings"
CMS_NAV_CACHE_KEY = "pocket3d:cms:nav_pages"
CMS_PAGE_CACHE_PREFIX = "pocket3d:cms:page:"


def invalidate_public_settings_cache():
    cache.delete(PUBLIC_SETTINGS_CACHE_KEY)


def invalidate_cms_cache(slug=None):
    cache.delete(CMS_NAV_CACHE_KEY)
    cache.delete(SITEMAP_CACHE_KEY)
    if slug:
        cache.delete(f"{CMS_PAGE_CACHE_PREFIX}{slug}")


@receiver([post_save, post_delete], sender=BusinessSettings)
def _on_business_settings_changed(sender, using, **kwargs):
    # Retain legacy cache invalidation for compatibility; no request reads these keys.
    transaction.on_commit(invalidate_public_settings_cache, using=using, robust=True)


@receiver([post_save, post_delete], sender=CmsPage)
def _on_cms_page_changed(sender, instance, using, **kwargs):
    slug = getattr(instance, "slug", None)
    transaction.on_commit(lambda: invalidate_cms_cache(slug), using=using, robust=True)


@receiver([post_save, post_delete], sender=Product)
def _on_product_changed(sender, using, **kwargs):
    transaction.on_commit(lambda: cache.delete(SITEMAP_CACHE_KEY), using=using, robust=True)


@receiver([post_save, post_delete], sender=Category)
def _on_category_changed(sender, using, **kwargs):
    transaction.on_commit(lambda: cache.delete(SITEMAP_CACHE_KEY), using=using, robust=True)
