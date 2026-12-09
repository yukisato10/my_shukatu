import 'package:flutter/widgets.dart';

/// IndexedStack preserves pages, while only the selected page may request ads.
class AdVisibilityScope extends InheritedWidget {
  const AdVisibilityScope({
    super.key,
    required this.visible,
    required super.child,
  });
  final bool visible;
  static bool of(BuildContext context) =>
      context
          .dependOnInheritedWidgetOfExactType<AdVisibilityScope>()
          ?.visible ??
      true;
  @override
  bool updateShouldNotify(AdVisibilityScope oldWidget) =>
      visible != oldWidget.visible;
}
