from django.urls import path

from . import seo, views


app_name = 'shop'


urlpatterns = [
    # Home / product list
    path(
        '',
        views.product_list,
        name='product_list'
    ),

    # Cart (declared before <slug:category_slug> so "carrito" is not treated
    # as a category)
    path('carrito/', views.cart_detail, name='cart_detail'),
    path('carrito/agregar/<int:product_id>/', views.cart_add, name='cart_add'),
    path('carrito/actualizar/<int:product_id>/', views.cart_update, name='cart_update'),
    path('carrito/eliminar/<int:product_id>/', views.cart_remove, name='cart_remove'),
    path('carrito/vaciar/', views.cart_clear, name='cart_clear'),
    path('cupon/aplicar/', views.coupon_apply, name='coupon_apply'),
    path('cupon/quitar/', views.coupon_remove, name='coupon_remove'),
    path('puntos/guardar/', views.loyalty_save, name='loyalty_save'),
    path('puntos/quitar/', views.loyalty_remove, name='loyalty_remove'),

    # Sale, checkout and orders (before <slug:category_slug>)
    path('rebajas/', views.sale_list, name='sale_list'),
    path('checkout/', views.checkout, name='checkout'),
    path(
        'pago/estado/<uuid:token>/',
        views.stripe_payment_status,
        name='stripe_payment_status',
    ),
    path('pagar/<uuid:token>/', views.pay_order, name='pay_order'),
    path('stripe/webhook/', views.stripe_webhook, name='stripe_webhook'),
    path('pedido/<uuid:token>/', views.order_detail, name='order_detail'),

    # SEO endpoints (before the category slug catch-all)
    path('robots.txt', seo.robots_txt, name='robots_txt'),
    path('sitemap.xml', seo.sitemap_xml, name='sitemap_xml'),

    # Products filtered by category
    path(
        '<slug:category_slug>/',
        views.product_list,
        name='product_list_by_category'
    ),

    # Product detail
    path(
        '<int:id>/<slug:slug>/',
        views.product_detail,
        name='product_detail'
    ),
]
