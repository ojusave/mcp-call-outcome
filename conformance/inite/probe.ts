// Injected into the pinned INITE test suite's existing describe block.
// Real AgentPaymentsService and PostgreSQL; signer, identity entry and network
// are the upstream fixture's test doubles. No transfer, no production accounts.
  it('FSIG #20 independent payer-side observations', async () => {
    const { writeFileSync } = await import('node:fs');
    const endpoint = '/v1/wallet/agent-budget';
    const http = () => request(app.getHttpServer());
    const agents = app.get(WalletAgentsService);
    const wallet = await agents.walletOf(PERSON);
    const limits = { perPayment: '1', daily: '1', monthly: '1' };
    const rows = await Promise.all(
      ['fsig-a', 'fsig-b'].map((name) =>
        prisma.walletAgent.create({
          data: {
            walletId: wallet.id,
            agentDid: 'did:example:' + name,
            clientId: name,
            requested: limits,
            limits,
            status: 'active',
          },
        }),
      ),
    );
    const ids = rows.map((row) => row.id);
    const payer = app.get(AgentPaymentsService);
    const signer = jest.spyOn(payer, 'sign').mockResolvedValue('0x01');
    const enter = jest.spyOn(agents, 'enter');
    const server = 'https://shop.example/mcp';
    const observations: Record<string, unknown>[] = [];
    const reportPath = process.env.FSIG_INITE_REPORT;
    if (!reportPath) throw new Error('Set FSIG_INITE_REPORT');
    const report = () => writeFileSync(reportPath, JSON.stringify({
      upstream: 'inite-ai/inite-billing-service',
      commit: 'a54a317531ebf36b63ba16df485c7e1ea1140ba3',
      scope: 'payer-only; real service and PostgreSQL; simulated signer, no settlement',
      fullContract: 'unproven',
      observations,
    }, null, 2) + '\n');
    const context = (index: number) => ({
      ownerDid: PERSON, agentDid: rows[index].agentDid,
      clientId: rows[index].clientId, requested: limits,
    });
    const pay = (index: number, operationKey: string) => payer.signToolPayment(
      context(index),
      {
        server, tool: 'lookup', arguments: {}, maxAmount: '0.02', operationKey,
        paymentRequired: paymentRequired(
          { amountRaw: '20000', receiverAddress: SHOP, expiresAt: new Date(Date.now() + 600000) },
          { url: server, description: 'FSIG probe' },
        ),
      },
    );
    const durable = async () => (await prisma.walletAgentPayment.findMany({
      where: { agentId: { in: ids } },
      select: { id: true, agentId: true, nonce: true, operationHash: true,
        status: true, valueRaw: true },
      orderBy: { id: 'asc' },
    })).map((row) => ({ ...row, actor: rows.findIndex((agent) => agent.id === row.agentId) }));
    const errorReason = (r: PromiseSettledResult<unknown>) => r.status === 'rejected'
      ? String(r.reason?.reason ?? r.reason?.message ?? r.reason) : null;
    // All callers reach the service's entry boundary before any is released.
    // This forces overlapping attempts without replacing its reservation path.
    const race = async (name: string, indexes: number[], key: string) => {
      let arrivals = 0;
      let release!: () => void;
      const gate = new Promise<void>((resolve) => { release = resolve; });
      enter.mockImplementation(async (ctx) => {
        arrivals += 1;
        if (arrivals === indexes.length) release();
        await gate;
        return { wallet, agent: rows.find((row) => row.agentDid === ctx.agentDid)! };
      });
      const before = signer.mock.calls.length;
      const results = await Promise.allSettled(indexes.map((index) => pay(index, key)));
      const records = await durable();
      const row = {
        case: name,
        contenders: indexes.length,
        arrivals,
        fulfilled: results.filter((r) => r.status === 'fulfilled').length,
        rejected: results.filter((r) => r.status === 'rejected').map(errorReason),
        signerInvocations: signer.mock.calls.length - before,
        reservationRows: records,
        singleSignerCriterion: signer.mock.calls.length - before === 1 ? 'pass' : 'fail',
        committedTransfers: 'unobserved',
      };
      observations.push(row);
      report();
      expect(arrivals).toBe(indexes.length);
      expect(records).toHaveLength(1);
      expect(records[0].operationHash).toBeTruthy();
      expect(records[0].valueRaw).toBe('20000');
      return row;
    };

    try {
      await asPerson(http().put(endpoint)).send({ daily: '0.06', monthly: '1' }).expect(200);
      const cross = await race('cross-agent same operation', [0, 1], 'fsig_cross_000000001');
      expect(cross.fulfilled).toBe(1);
      expect(cross.rejected).toEqual(['operation_conflict']);
      expect(cross.signerInvocations).toBe(1);

      // Seed ONLY the payer-side settled flag to exercise the owner guard after
      // settlement. This is not proof of settlement or saved-result access.
      const stored = (await durable())[0];
      await prisma.walletAgentPayment.update({ where: { id: stored.id }, data: { status: 'paid' } });
      enter.mockImplementation(async (ctx) => ({
        wallet, agent: rows.find((row) => row.agentDid === ctx.agentDid)!,
      }));
      const before = signer.mock.calls.length;
      const result = await Promise.allSettled([pay(1 - stored.actor, 'fsig_cross_000000001')]);
      const settledGuard = {
        case: 'cross-agent same operation after seeded paid status',
        rejected: errorReason(result[0]),
        signerInvocations: signer.mock.calls.length - before,
        reservationRows: await durable(),
        settlement: 'seeded, not performed',
        savedResultAccess: 'unproven',
      };
      observations.push(settledGuard);
      report();
      expect(settledGuard.rejected).toBe('operation_conflict');
      expect(settledGuard.signerInvocations).toBe(0);
      expect(settledGuard.reservationRows).toHaveLength(1);

      // Same agent, same key, concurrent client workers: do not replace the
      // actual retry behavior with the reference implementation's atomic claim.
      for (const contenders of [2, 8]) {
        await prisma.walletAgentPayment.deleteMany({ where: { agentId: { in: ids } } });
        await race('same-agent ' + contenders + ' contenders', Array(contenders).fill(0),
          'fsig_same_00000000' + contenders);
      }
    } finally {
      report();
      enter.mockRestore();
      signer.mockRestore();
      await prisma.walletAgentPayment.deleteMany({ where: { agentId: { in: ids } } });
      await prisma.walletAgent.deleteMany({ where: { id: { in: ids } } });
      await asPerson(http().delete(endpoint)).expect(200, { daily: null, monthly: null });
    }
  });
