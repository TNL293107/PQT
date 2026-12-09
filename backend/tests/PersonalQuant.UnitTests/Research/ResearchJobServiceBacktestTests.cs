using PersonalQuant.Application.Research;
using PersonalQuant.Domain.Research;

namespace PersonalQuant.UnitTests.Research;

/// <summary>
/// Verifies the <c>backtest</c> kind (sprint 12 phase 2): what is queued for the worker, and
/// that a backtest is refused until its experiment is pre-registered (ADR-040).
/// </summary>
public sealed partial class ResearchJobServiceTests
{
    private const string BacktestDataset = "c0ffee0123456789";

    private const string BacktestExperiment = "backtest/c0ffee0123456789/top_quantile";

    [Fact]
    public async Task A_backtest_is_queued_with_the_payload_the_worker_reads()
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(PreRegistered());

        var submission = await harness.Service.SubmitBacktestAsync(Backtest(), TestContext.Current.CancellationToken);

        var job = Assert.Single(harness.Jobs.Added);
        Assert.True(submission.Queued, submission.Refusal);
        Assert.Equal("backtest", job.Kind);
        AssertSameJson(JobFixture("backtest"), job.Payload);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
        Assert.Empty(harness.Experiments.Added);
    }

    [Fact]
    public async Task A_backtest_of_an_experiment_never_pre_registered_is_refused_and_stages_nothing()
    {
        // ADR-040: the holdout is fixed before the first trial, so a backtest never
        // creates its experiment, as the other kinds do.
        var harness = new Harness(versions: [1]);

        var submission = await harness.Service.SubmitBacktestAsync(Backtest(), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("holdout_periods", submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
        Assert.Empty(harness.Experiments.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_backtest_of_an_experiment_without_a_holdout_is_refused()
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(Experiment.Define(BacktestExperiment, null, Now));

        var submission = await harness.Service.SubmitBacktestAsync(Backtest(), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Contains("holdout_periods", submission.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Jobs.Added);
    }

    [Theory]
    [InlineData("feature", "")]
    [InlineData("quantiles", "0")]
    [InlineData("participation", "0")]
    [InlineData("participation", "1.5")]
    [InlineData("capital", "0")]
    [InlineData("sell_tax", "1")]
    [InlineData("buy_fee", "-0.001")]
    [InlineData("dataset", "not-a-dataset")]
    [InlineData("transform", "zz-9")]
    public async Task A_backtest_the_worker_would_refuse_creates_no_job(string field, string value)
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(PreRegistered());
        var request = field switch
        {
            "feature" => Backtest() with { Feature = value },
            "quantiles" => Backtest() with { Quantiles = int.Parse(value, System.Globalization.CultureInfo.InvariantCulture) },
            "participation" => Backtest() with { Participation = Parse(value) },
            "capital" => Backtest() with { InitialCapital = Parse(value) },
            "sell_tax" => Backtest() with { SellTax = Parse(value) },
            "buy_fee" => Backtest() with { BuyFee = Parse(value) },
            "dataset" => Backtest() with { DatasetId = value },
            _ => Backtest() with { TransformVersion = value },
        };

        var submission = await harness.Service.SubmitBacktestAsync(request, TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_backtest_over_a_dataset_with_no_build_creates_no_job()
    {
        var harness = new Harness(versions: []);
        harness.Experiments.Hold(PreRegistered());

        var submission = await harness.Service.SubmitBacktestAsync(Backtest(), TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
    }

    private static Experiment PreRegistered()
    {
        var experiment = Experiment.Define(BacktestExperiment, null, Now);
        experiment.PreRegister(8, """{"holdout":8,"regime_lookback":60}""");
        return experiment;
    }

    private static decimal Parse(string value) =>
        decimal.Parse(value, System.Globalization.CultureInfo.InvariantCulture);

    private static BacktestRequest Backtest() =>
        new(
            BacktestDataset,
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
}
