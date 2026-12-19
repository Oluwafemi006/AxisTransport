import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/formatters.dart';
import '../../core/session.dart';
import '../../shared/parcel_link.dart';

/// Personnel : retrouver un colis par code, téléphone ou nom, voir où il en est et le partager.
class StaffParcelSearchScreen extends ConsumerStatefulWidget {
  const StaffParcelSearchScreen({super.key});

  @override
  ConsumerState<StaffParcelSearchScreen> createState() =>
      _StaffParcelSearchScreenState();
}

class _StaffParcelSearchScreenState
    extends ConsumerState<StaffParcelSearchScreen> {
  final _query = TextEditingController();
  List<Map<String, dynamic>>? _rows;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    if (_busy || _query.text.trim().isEmpty) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final rows = await ref
          .read(apiClientProvider)
          .searchStaffParcels(_query.text.trim());
      if (mounted) {
        setState(() => _rows = rows.cast<Map<String, dynamic>>());
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    return Scaffold(
      appBar: AppBar(title: const Text('Rechercher un colis')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextField(
            key: const Key('parcel-search'),
            controller: _query,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => _search(),
            decoration: InputDecoration(
              hintText: 'Code, téléphone ou nom',
              suffixIcon: IconButton(
                tooltip: 'Rechercher',
                icon: const Icon(Icons.search),
                onPressed: _busy ? null : _search,
              ),
            ),
          ),
          const SizedBox(height: 16),
          if (_busy) const Center(child: CircularProgressIndicator()),
          if (_error != null) Text(_error!),
          if (!_busy && rows != null && rows.isEmpty)
            const Text('Aucun colis trouvé.'),
          if (!_busy && rows != null)
            for (final row in rows) _ParcelCard(row),
        ],
      ),
    );
  }
}

class _ParcelCard extends StatelessWidget {
  const _ParcelCard(this.row);

  final Map<String, dynamic> row;

  @override
  Widget build(BuildContext context) {
    final code = '${row['tracking_number'] ?? ''}';
    final paid = row['paid'] == true;
    final excess = row['kind'] == 'EXCESS_BAGGAGE';
    final amount = row['amount'] as num?;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${row['origin']} → ${row['destination']}',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            if (excess) const Text('Excédent de bagage'),
            Text('${row['state_label']} · ${paid ? 'Payé' : 'Non payé'}'),
            if (code.isNotEmpty) SelectableText(code),
            Text(
              '${excess ? 'Voyageur' : 'Expéditeur'} : ${row['sender_name']} · ${row['sender_phone']}',
            ),
            if (!excess)
              Text(
                'Destinataire : ${row['recipient_name']} · ${row['recipient_phone']}',
              ),
            if (amount != null) Text(formatMoney(amount, 'FCFA')),
            if (paid && code.isNotEmpty)
              TextButton.icon(
                icon: const Icon(Icons.share_outlined),
                label: const Text('Partager'),
                onPressed: () => shareParcel(code),
              ),
          ],
        ),
      ),
    );
  }
}
