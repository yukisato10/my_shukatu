import UIKit
import GoogleMobileAds
import google_mobile_ads

class NativeAdFactory: NSObject, FLTNativeAdFactory {
  func createNativeAd(
    _ nativeAd: NativeAd,
    customOptions: [AnyHashable: Any]? = nil
  ) -> NativeAdView {
    // Keep the existing 120pt list slot. The SDK owns the top-right AdChoices
    // overlay; no clipping, custom click handlers, or overlapping assets.
    let view = NativeAdView(frame: CGRect(x: 0, y: 0, width: 320, height: 120))
    view.backgroundColor = .systemBackground

    let badge = UILabel()
    badge.text = "広告"
    badge.font = .systemFont(ofSize: 10, weight: .medium)
    badge.textColor = .darkGray
    badge.textAlignment = .center
    badge.layer.borderColor = UIColor.gray.cgColor
    badge.layer.borderWidth = 0.5
    badge.isUserInteractionEnabled = false

    let media = MediaView()
    media.contentMode = .scaleAspectFit
    media.mediaContent = nativeAd.mediaContent
    view.mediaView = media

    let icon = UIImageView(image: nativeAd.icon?.image)
    icon.contentMode = .scaleAspectFit
    icon.isHidden = nativeAd.icon == nil
    view.iconView = icon

    let headline = UILabel()
    headline.text = nativeAd.headline
    headline.font = .systemFont(ofSize: 13, weight: .semibold)
    headline.numberOfLines = 2
    view.headlineView = headline

    let advertiser = UILabel()
    advertiser.text = nativeAd.advertiser
    advertiser.font = .systemFont(ofSize: 11)
    advertiser.isHidden = nativeAd.advertiser == nil
    view.advertiserView = advertiser

    let cta = UIButton(type: .system)
    cta.setTitle(nativeAd.callToAction, for: .normal)
    cta.titleLabel?.font = .systemFont(ofSize: 12, weight: .semibold)
    cta.isHidden = nativeAd.callToAction == nil
    cta.isUserInteractionEnabled = false
    view.callToActionView = cta

    let assets: [UIView] = [media, badge, icon, headline, advertiser, cta]
    for asset in assets {
      asset.translatesAutoresizingMaskIntoConstraints = false
      view.addSubview(asset)
    }
    NSLayoutConstraint.activate([
      media.leadingAnchor.constraint(equalTo: view.leadingAnchor),
      media.topAnchor.constraint(equalTo: view.topAnchor),
      media.widthAnchor.constraint(equalToConstant: 120),
      media.heightAnchor.constraint(equalToConstant: 120),
      badge.leadingAnchor.constraint(equalTo: media.trailingAnchor, constant: 12),
      badge.topAnchor.constraint(equalTo: view.topAnchor, constant: 4),
      badge.widthAnchor.constraint(equalToConstant: 32),
      badge.heightAnchor.constraint(equalToConstant: 16),
      headline.leadingAnchor.constraint(
        equalTo: nativeAd.icon == nil ? badge.leadingAnchor : icon.trailingAnchor,
        constant: nativeAd.icon == nil ? 0 : 8),
      headline.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -12),
      headline.topAnchor.constraint(equalTo: view.topAnchor, constant: 28),
      headline.heightAnchor.constraint(equalToConstant: 34),
      icon.leadingAnchor.constraint(equalTo: badge.leadingAnchor),
      icon.topAnchor.constraint(equalTo: view.topAnchor, constant: 28),
      icon.widthAnchor.constraint(equalToConstant: 32),
      icon.heightAnchor.constraint(equalToConstant: 32),
      advertiser.leadingAnchor.constraint(equalTo: badge.leadingAnchor),
      advertiser.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -12),
      advertiser.topAnchor.constraint(equalTo: view.topAnchor, constant: 66),
      advertiser.heightAnchor.constraint(equalToConstant: 18),
      cta.leadingAnchor.constraint(equalTo: badge.leadingAnchor),
      cta.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -12),
      cta.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -4),
      cta.heightAnchor.constraint(equalToConstant: 26),
    ])
    // Register all assets before assigning the ad so the SDK handles clicks.
    view.nativeAd = nativeAd
    return view
  }
}
