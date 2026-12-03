ERPL WEBSITE — TESTIMONIALS VISIBLE / NETLIFY DEPLOY BUILD

This build fixes the Testimonials page rendering issue.

Root cause:
  The two testimonial cards carried the CSS class "reveal", but the standalone
  testimonials.html page had no JavaScript to add the companion "visible" class.
  As a result, both student cards were present in the HTML but rendered at opacity: 0.

Fixes in this build:
  - Removed the reveal dependency from both testimonial cards.
  - Added a defensive CSS visibility rule so the student content is always visible.
  - Moved Cerena Bond and Avneet Saroay's portraits to normal deployable image files:
      assets/testimonials/cerena-bond.jpg
      assets/testimonials/avneet-saroay.jpg
  - Preserved the existing ERPL visual language, navigation, single-line Testimonials
    title, preview quotations, and collapsible full testimonial text.

NETLIFY DEPLOYMENT
  1. Unzip this package.
  2. Upload the entire unzipped folder to Netlify, with index.html at the web root.
  3. Replace the previous deployment rather than uploading testimonials.html alone.
  4. Direct test URL after deployment: /testimonials.html
