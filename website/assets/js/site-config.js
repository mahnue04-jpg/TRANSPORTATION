/* Public, non-secret site settings only. Do not put SMTP, API, or Stripe keys here. */
window.AMICOR_SITE = {
  siteOrigin: "https://getamicor.com",
  formEndpoint: "/api/leads",
  publicContactEmail: "info@getamicor.com",
  /* GA4 web stream "AMICOR NOVA" — single measurement destination for this public site. */
  gaMeasurementId: "G-2NBTZCC6Q1",
  gaPropertyId: "520890166",
  gaStreamId: "16245354763",
  /*
   * Historical GTM container remains unpublished/incorrect for this stream.
   * Keep empty so the site loads only G-2NBTZCC6Q1 via analytics.js (no duplicate page_view).
   * Owner may set this later only after republishing GTM tags to G-2NBTZCC6Q1 alone.
   */
  gtmContainerId: ""
};
