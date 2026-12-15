import "./globals.css";

export const metadata = {
  title: "AMICOR Growth Customer Pilot | AMICOR",
  description:
    "Supervised AMICOR Growth customer pilot with durable server storage, schedules, TEST checkout, and enterprise readback.",
  robots: { index: false, follow: true },
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
