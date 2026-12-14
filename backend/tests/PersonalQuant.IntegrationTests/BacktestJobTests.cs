using Microsoft.Extensions.DependencyInjection;
using Npgsql;
using PersonalQuant.Application.Research;

namespace PersonalQuant.IntegrationTests;

/// <summary>
/// The <c>backtest</c> kind and ADR-040's pre-registration, against real PostgreSQL
/// migrated by the real host (sprint 12 phase 2). Numbers are invented (ADR-041).
/// </summary>
/// <param name="containers">Shared container fixture.</param>
[Collection(DependencyContainerTests.Name)]
public sealed class BacktestJobTests(DependencyContainerFixture containers) : IDisposable
{
    private const string Dataset = "c0ffee0123456789";

    private const string ExperimentName = "backtest/c0ffee0123456789/top_quantile";

    private readonly string _datasets = Directory.CreateTempSubdirectory("pqt-bt-").FullName;

    [Fact]
    public async Task A_backtest_is_queued_only_once_its_experiment_is_pre_registered()
    {
        Assert.SkipWhen(containers.UnavailableReason is not null, containers.UnavailableReason ?? string.Empty);

        // The store lists a build by its folder.
        Directory.CreateDirectory(Path.Combine(_datasets, Dataset, "v1"));
        var database = await containers.CreateDatabaseAsync("bt_job_" + Guid.NewGuid().ToString("N")[..8]);
        await using var factory = PersonalQuantApiFactory.WithDatasetDirectory(database, containers.Redis, _datasets);
        var cancellation = TestContext.Current.CancellationToken;

        // Unregistered: refused, and nothing written.
        using (var scope = factory.Services.CreateScope())
        {
            var refused = await scope.ServiceProvider.GetRequiredService<IResearchJobService>()
                .SubmitBacktestAsync(Request(), cancellation);

            Assert.False(refused.Queued);
            Assert.Contains("holdout_periods", refused.Refusal, StringComparison.Ordinal);
        }

        // Pre-registered the way `pqt research experiment register` does it.
        using (var scope = factory.Services.CreateScope())
        {
            var registration = await scope.ServiceProvider.GetRequiredService<IResearchJobService>()
                .RegisterExperimentAsync(ExperimentName, 8, """{"holdout": 8, "regime_lookback": 60}""", cancellation);

            Assert.Null(registration.Refusal);
        }

        using (var scope = factory.Services.CreateScope())
        {
            var queued = await scope.ServiceProvider.GetRequiredService<IResearchJobService>()
                .SubmitBacktestAsync(Request(), cancellation);

            Assert.True(queued.Queued, queued.Refusal);
            Assert.Equal("backtest", queued.Job!.Kind);

            // A validation of it, queued under its own kind (sprint 13 phase 2).
            var validation = await scope.ServiceProvider.GetRequiredService<IResearchJobService>()
                .SubmitValidationAsync(new ValidationRequest(ExperimentName, "pbo"), cancellation);

            Assert.True(validation.Queued, validation.Refusal);
            Assert.Equal("validation", validation.Job!.Kind);
        }

        // What the worker reads as quant_research: the holdout and the jsonb, and
        // exactly one queued backtest job.
        await using var connection = await ConnectAsResearchAsync(database);
        await using var read = new NpgsqlCommand(
            "SELECT holdout_periods, pre_registered_params->>'regime_lookback', "
                + "(SELECT count(*) FROM research.jobs WHERE kind = 'backtest' AND status = 'queued') "
                + "FROM research.experiments WHERE name = @name",
            connection);
        read.Parameters.AddWithValue("name", ExperimentName);
        await using var reader = await read.ExecuteReaderAsync(cancellation);

        Assert.True(await reader.ReadAsync(cancellation));
        Assert.Equal(8, reader.GetInt32(0));
        Assert.Equal("60", reader.GetString(1));
        Assert.Equal(1L, reader.GetInt64(2));
    }

    /// <inheritdoc />
    public void Dispose() => Directory.Delete(_datasets, recursive: true);

    private static BacktestRequest Request() =>
        new(
            Dataset,
            Feature: "momentum_3_0",
            TransformVersion: "raw",
            Quantiles: 3,
            Participation: 0.1m,
            InitialCapital: 100_000_000m,
            BuyFee: 0.0015m,
            SellFee: 0.0016m,
            SellTax: 0.001m,
            Spread: 0.0012m,
            Slippage: 0.0007m);

    private static async Task<NpgsqlConnection> ConnectAsResearchAsync(
        (string Host, int Port, string Database, string Username, string Password) database)
    {
        var connection = new NpgsqlConnection(new NpgsqlConnectionStringBuilder
        {
            Host = database.Host,
            Port = database.Port,
            Database = database.Database,
            Username = "quant_research",
            Password = PersonalQuantApiFactory.ResearchPassword,
        }.ConnectionString);

        await connection.OpenAsync(TestContext.Current.CancellationToken);
        return connection;
    }
}
