from django import forms

from .models import Order


class CheckoutForm(forms.ModelForm):
    """Shipping details for an order."""

    class Meta:
        model = Order
        fields = (
            'first_name',
            'last_name',
            'email',
            'phone',
            'address',
            'address2',
            'city',
            'state',
            'postal_code',
            'country',
            'notes',
        )
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
            'first_name': forms.TextInput(attrs={'autocomplete': 'given-name'}),
            'last_name': forms.TextInput(attrs={'autocomplete': 'family-name'}),
            'email': forms.EmailInput(attrs={'autocomplete': 'email'}),
            'phone': forms.TextInput(attrs={'autocomplete': 'tel'}),
            'address': forms.TextInput(attrs={'autocomplete': 'street-address'}),
            'city': forms.TextInput(attrs={'autocomplete': 'address-level2'}),
            'state': forms.TextInput(attrs={'autocomplete': 'address-level1'}),
            'postal_code': forms.TextInput(attrs={'autocomplete': 'postal-code'}),
            'country': forms.TextInput(attrs={'autocomplete': 'country-name'}),
        }
