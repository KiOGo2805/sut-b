from playwright.sync_api import Page, Locator, expect


class DeliveryPage:
    def __init__(self, page: Page, base_url: str):
        self.page = page
        self.base_url = base_url

        self.shipment_form: Locator = page.get_by_test_id("shipment-form")
        self.reference_input: Locator = self.shipment_form.locator('input[name="reference"]')
        self.customer_id_input: Locator = self.shipment_form.locator('input[name="customerId"]')
        self.parcel_id_input: Locator = self.shipment_form.locator('input[name="parcelId"]')
        self.distance_input: Locator = self.shipment_form.locator('input[name="distance"]')
        self.urgent_checkbox: Locator = self.shipment_form.locator('input[name="urgent"]')
        self.pickup_checkbox: Locator = self.shipment_form.locator('input[name="pickup"]')
        self.coupon_checkbox: Locator = self.shipment_form.locator('input[name="coupon"]')
        self.create_shipment_btn: Locator = self.shipment_form.locator("button")

        self.result_card: Locator = page.get_by_test_id("shipment-result")
        self.shipment_id: Locator = page.get_by_test_id("shipment-id")
        self.shipment_reference: Locator = page.locator("#shipment-reference")
        self.shipment_status: Locator = page.get_by_test_id("shipment-status")
        self.base_fee: Locator = page.get_by_test_id("shipment-baseFee")
        self.adjustment: Locator = page.get_by_test_id("shipment-adjustment")
        self.total: Locator = page.get_by_test_id("shipment-total")

        self.dispatch_btn: Locator = page.locator("#dispatch")
        self.deliver_btn: Locator = page.locator("#deliver")
        self.cancel_btn: Locator = page.locator("#cancel")

        self.notice_banner: Locator = page.get_by_role("status")
        self.error_banner: Locator = page.get_by_role("alert")

    def open(self) -> None:
        self.page.goto(f"{self.base_url}/index.html")
        expect(self.shipment_form).to_be_visible()

    def create_shipment(
        self,
        reference: str,
        customer_id: int,
        parcel_id: int,
        distance_km: int = 100,
        coupon_valid: bool = False,
        urgent: bool = False,
        pickup: bool = False,
    ) -> None:
        self.reference_input.fill(reference)
        self.customer_id_input.fill(str(customer_id))
        self.parcel_id_input.fill(str(parcel_id))
        self.distance_input.fill(str(distance_km))

        self.urgent_checkbox.set_checked(urgent)
        self.pickup_checkbox.set_checked(pickup)
        self.coupon_checkbox.set_checked(coupon_valid)

        self.create_shipment_btn.click()
        expect(self.result_card).to_be_visible()

    def dispatch(self) -> None:
        self.dispatch_btn.click()

    def deliver(self) -> None:
        self.deliver_btn.click()

    def cancel(self) -> None:
        self.cancel_btn.click()

    def reload_and_wait(self) -> None:
        self.page.reload()
        expect(self.result_card).to_be_visible()