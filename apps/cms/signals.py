from django.core.cache import cache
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
def _on_business_settings_changed(sender, **kwargs):
    invalidate_public_settings_cache()


@receiver([post_save, post_delete], sender=CmsPage)
def _on_cms_page_changed(sender, instance, **kwargs):
    invalidate_cms_cache(slug=getattr(instance, "slug", None))


@receiver([post_save, post_delete], sender=Product)
def _on_product_changed(sender, **kwargs):
    cache.delete(SITEMAP_CACHE_KEY)


@receiver([post_save, post_delete], sender=Category)
def _on_category_changed(sender, **kwargs):
    cache.delete(SITEMAP_CACHE_KEY)
