using PersonalQuant.Application.Abstractions;
using PersonalQuant.Application.Research;
using PersonalQuant.Domain.Research;
using PersonalQuant.UnitTests.MarketData.Fakes;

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
    public async Task Excluded_tickers_are_queued_sorted_so_the_same_set_is_the_same_trial()
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(PreRegistered());

        await harness.Service.SubmitBacktestAsync(
            Backtest() with { Exclude = ["FFF", "AAA"] }, TestContext.Current.CancellationToken);

        Assert.Contains("\"exclude\":[\"AAA\",\"FFF\"]", Assert.Single(harness.Jobs.Added).Payload, StringComparison.Ordinal);
    }

    [Theory]
    [InlineData("bbb")]
    [InlineData("BB-B")]
    [InlineData("")]
    [InlineData("BBB,BBB")]
    public async Task An_exclusion_that_is_not_a_set_of_tickers_creates_no_job(string tickers)
    {
        var harness = new Harness(versions: [1]);
        harness.Experiments.Hold(PreRegistered());

        var submission = await harness.Service.SubmitBacktestAsync(
            Backtest() with { Exclude = tickers.Split(',') }, TestContext.Current.CancellationToken);

        Assert.False(submission.Queued);
        Assert.Empty(harness.Jobs.Added);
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

    [Fact]
    public async Task Registering_a_new_experiment_fixes_its_holdout_and_saves_it()
    {
        var harness = new Harness(versions: [1]);

        var registration = await harness.Service.RegisterExperimentAsync(
            BacktestExperiment, 8, """{"holdout":8,"regime_lookback":60}""", TestContext.Current.CancellationToken);

        var staged = Assert.Single(harness.Experiments.Added);
        Assert.Same(staged, registration.Experiment);
        Assert.Equal(8, staged.HoldoutPeriods);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task Registering_an_existing_experiment_without_a_holdout_fixes_it_in_place()
    {
        var harness = new Harness(versions: [1]);
        var held = Experiment.Define(BacktestExperiment, null, Now);
        harness.Experiments.Hold(held);

        var registration = await harness.Service.RegisterExperimentAsync(
            BacktestExperiment, 6, "{}", TestContext.Current.CancellationToken);

        Assert.Same(held, registration.Experiment);
        Assert.Equal(6, held.HoldoutPeriods);
        Assert.Empty(harness.Experiments.Added);
        Assert.Equal(1, harness.UnitOfWork.SaveCount);
    }

    [Theory]
    // Already registered: the holdout is fixed once (DomainStateException).
    [InlineData(BacktestExperiment, 6, "{}", "already fixed")]
    [InlineData("backtest/c0ffee0123456789/fresh", 0, "{}", "1 to 1000")]
    [InlineData("backtest/c0ffee0123456789/fresh", 1001, "{}", "1 to 1000")]
    [InlineData("backtest/c0ffee0123456789/fresh", 8, "[8]", "JSON object")]
    [InlineData("backtest/c0ffee0123456789/fresh", 8, "{oops", "JSON object")]
    [InlineData("Not A Name", 8, "{}", "not an experiment name")]
    public async Task A_registration_the_domain_refuses_saves_nothing(
        string name, int holdout, string parameters, string reason)
    {
        var harness = new Harness(versions: [1]);
        var held = PreRegistered();
        harness.Experiments.Hold(held);

        var registration = await harness.Service.RegisterExperimentAsync(
            name, holdout, parameters, TestContext.Current.CancellationToken);

        Assert.Null(registration.Experiment);
        Assert.Contains(reason, registration.Refusal, StringComparison.Ordinal);
        Assert.Empty(harness.Experiments.Added);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
        Assert.Equal(8, held.HoldoutPeriods);
    }

    [Fact]
    public async Task An_experiment_that_already_ran_a_trial_cannot_take_a_holdout()
    {
        // ADR-040: the holdout is fixed before the first trial.
        var harness = new Harness(versions: [1]);
        var held = Experiment.Define("phase-7", null, Now);
        harness.Experiments.Hold(held);
        harness.Runs.Held.Add(new ResearchRunView(
            (ResearchRun)Activator.CreateInstance(typeof(ResearchRun), nonPublic: true)!, "phase-7"));

        var registration = await harness.Service.RegisterExperimentAsync(
            "phase-7", 8, "{}", TestContext.Current.CancellationToken);

        Assert.Null(registration.Experiment);
        Assert.Contains("already has runs", registration.Refusal, StringComparison.Ordinal);
        Assert.Null(held.HoldoutPeriods);
        Assert.Equal(0, harness.UnitOfWork.SaveCount);
    }

    [Fact]
    public async Task A_registration_that_loses_a_race_for_the_name_is_refused()
    {
        var experiments = new FakeExperimentRepository();
        var service = new ResearchJobService(
            new FakeJobRepository(), experiments, new FakeRuns(), new VersionsOnlyStore([1]),
            new RacingUnitOfWork(), new FakeClock(Now));

        var registration = await service.RegisterExperimentAsync(
            BacktestExperiment, 8, "{}", TestContext.Current.CancellationToken);

        Assert.Null(registration.Experiment);
        Assert.Contains("concurrent", registration.Refusal, StringComparison.Ordinal);
    }

    private sealed class RacingUnitOfWork : IUnitOfWork
    {
        public Task<int> SaveChangesAsync(CancellationToken cancellationToken = default) =>
            throw new UniqueConstraintException("ux_experiments_name");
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
            Slippage: 0.0007m,
            Exclude: ["BBB"]);
}
