"""The one confirmation that every removal at the table goes through."""

from playwright.sync_api import expect


def confirm_removal(page):
    modal = page.locator(".removal-modal")
    expect(modal).to_be_visible()
    modal.locator("[type=submit]").click()
    expect(modal).to_have_count(0)
