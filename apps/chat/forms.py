"""Forms for starting a chat and composing a text message."""

from django import forms

from apps.chat.services import MAX_MESSAGE_LENGTH


class MessageForm(forms.Form):
    text = forms.CharField(
        label="Message",
        max_length=MAX_MESSAGE_LENGTH,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "maxlength": MAX_MESSAGE_LENGTH,
                "placeholder": "Write a message...",
            }
        ),
    )


class StartChatForm(forms.Form):
    username = forms.CharField(label="Username", max_length=150, strip=True)
