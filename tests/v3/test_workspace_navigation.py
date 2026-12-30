"""The sidebar uses existing synthetic read endpoints and leaves chat state intact."""
import pytest
from test_m16_playground_activation import chromium, omid_page, workflow_app, agent_repo, demo_app


def test_banking_pages_mask_data_and_preserve_the_composer(omid_page):
    page, client, provider = omid_page
    current = page.locator('#v3-bank-nav [aria-current=page]')
    assert current.inner_text() == "نمای بانکی"
    page.click('#v3-load-accounts')
    page.wait_for_selector('.bank-data-row')
    page.click('#v3-theme')
    page.locator('.bank-data-row').nth(1).click()
    assert 'حقوق' in page.locator('#v3-balance-label').inner_text()
    page.click('[data-bank-tab=loans]')
    assert 'ماندهٔ بدهی' in page.locator('#v3-bank-rows').inner_text()
    page.click('[data-bank-tab=installments]')
    assert page.locator('#v3-bank-rows .bank-data-row').count()
    page.click('#v3-privacy')
    assert 'ریال' not in page.locator('#v3-empty').inner_text()
    page.fill('#v3-message', 'پیام ناتمام')
    page.click('[data-page=contacts]')
    page.wait_for_selector('.contact-row')
    assert 'SYN-' not in page.locator('#v3-page-content').inner_text()
    assert current.inner_text() == 'مخاطبان بانکی'
    assert not page.is_visible('#v3-message')
    page.fill('#v3-page-content input[type=search]', 'یافت نشود')
    assert not page.locator('.contact-row').count()
    page.click('[data-page=account]')
    assert page.is_visible('#v3-appearance')
    page.click('#v3-pages-return')
    assert page.input_value('#v3-message') == 'پیام ناتمام'
    assert len(client.get('/api/v3/conversations').json()['items']) == 1
    assert not provider.requests


def test_mobile_operations_are_read_only_and_drawer_closes(omid_page):
    page, _, provider = omid_page
    page.click('#v3-load-accounts')
    page.wait_for_selector('#v3-privacy')
    page.set_viewport_size({'width':375,'height':740})
    methods = []
    def history(route):
        methods.append(route.request.method)
        route.fulfill(json={'items':[dict(operation_id='test',expected_version=1,revision=0,
            plan={'kind':'TRANSFER'},synthetic=True,status='CANCELLED',generation_valid=True)]})
    page.route('**/financial-operations', history)
    page.evaluate('()=>{financialReady=true;setControls()}')
    page.click('#v3-menu')
    page.click('[data-page=operations]')
    page.wait_for_selector('.workspace-list .financial-receipt')
    assert 'لغو شده' in page.locator('.workspace-list').inner_text()
    assert not page.is_visible('#v3-sidebar')
    assert not page.locator('.workspace-list button').count()
    assert page.locator('#v3-page-content').evaluate('el => el.scrollWidth <= el.clientWidth')
    page.keyboard.press('Escape')
    assert page.is_visible('#v3-message')
    assert methods == ['GET'] and not provider.requests


@pytest.mark.parametrize('omid_page', [True], indirect=True)
def test_switch_user_controls_use_masked_active_profile(omid_page):
    page, _, _ = omid_page
    page.click('#v3-continue')
    page.click('[data-page=account]')
    text = page.locator('#v3-page-content').inner_text()
    assert 'کاربر اول' in text and '09000000012' not in text and '0000000011' not in text
    page.click('[data-control=profile]')
    page.select_option('#v3-profile-users','second')
    page.click('#v3-profiles-close')
    page.click('#v3-pages-return')
    page.click('[data-page=account]')
    assert 'کاربر اول' in page.locator('#v3-page-content').inner_text()
