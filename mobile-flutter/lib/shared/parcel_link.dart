import 'package:share_plus/share_plus.dart';

import '../features/profile/profile_menu.dart' show siteUrlFromApi;

/// Message partagé pour un colis payé : même page publique que sur le site (/c/<code>).
/// Sans adresse de site connue, seul le numéro est partagé.
String parcelShareText(String code, {String? site}) {
  final base = (site ?? siteUrlFromApi()).replaceAll(RegExp(r'/+$'), '');
  return base.isEmpty
      ? 'AXIS Transport : suivez votre colis avec le numéro $code'
      : 'AXIS Transport : suivez votre colis $code ici : $base/c/${Uri.encodeComponent(code)}';
}

/// Partage du téléphone : WhatsApp, SMS, e-mail, copie…
Future<void> shareParcel(String code) =>
    SharePlus.instance.share(ShareParams(text: parcelShareText(code)));
