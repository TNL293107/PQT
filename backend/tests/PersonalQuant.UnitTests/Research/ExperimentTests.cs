using PersonalQuant.Domain.Common;
using PersonalQuant.Domain.Research;

namespace PersonalQuant.UnitTests.Research;

/// <summary>
/// Verifies what an experiment may be named.
/// </summary>
public sealed class ExperimentTests
{
    private static readonly DateTimeOffset Now = new(2026, 10, 12, 4, 0, 0, TimeSpan.Zero);

    [Theory]
    [InlineData("momentum-vn30")]
    [InlineData("factors/value.v2")]
    public void A_name_of_the_documented_shape_is_accepted(string name) =>
        Assert.Equal(name, Experiment.Define(name, null, Now).Name);

    [Theory]
    [InlineData("")]
    [InlineData("Momentum")]
    [InlineData("-leading")]
    [InlineData("momentum vn30")]
    [InlineData("momentum-vn30\n")]
    public void A_name_outside_the_documented_shape_is_refused(string name)
    {
        // The same name must land in the same experiment; a trailing newline
        // would open a second one and split the trial count.
        Assert.Throws<DomainValidationException>(() => Experiment.Define(name, null, Now));
    }

    [Fact]
    public void A_new_experiment_has_no_holdout_until_one_is_pre_registered()
    {
        var experiment = Experiment.Define("backtest/0123456789abcdef/top_quantile", null, Now);

        Assert.Null(experiment.HoldoutPeriods);

        experiment.PreRegister(8, """{"holdout":8,"regime_lookback":60}""");

        Assert.Equal(8, experiment.HoldoutPeriods);
        Assert.Equal("""{"holdout":8,"regime_lookback":60}""", experiment.PreRegisteredParameters);
    }

    [Fact]
    public void Parameters_without_a_holdout_take_the_one_fixed()
    {
        // One source of truth: the stored parameters never disagree with holdout_periods.
        var experiment = Experiment.Define("backtest/0123456789abcdef/top_quantile", null, Now);

        experiment.PreRegister(6, """{ "regime_lookback": 60 }""");

        Assert.Equal("""{"regime_lookback":60,"holdout":6}""", experiment.PreRegisteredParameters);
    }

    [Fact]
    public void A_holdout_cannot_be_changed_once_fixed()
    {
        // ADR-040: the holdout is fixed before the first trial; moving it after
        // seeing results is exactly what pre-registration prevents.
        var experiment = Experiment.Define("backtest/0123456789abcdef/top_quantile", null, Now);
        experiment.PreRegister(8, "{}");

        Assert.Throws<DomainStateException>(() => experiment.PreRegister(6, "{}"));
        Assert.Equal(8, experiment.HoldoutPeriods);
    }

    [Theory]
    [InlineData(0, "{}")]
    [InlineData(-1, "{}")]
    [InlineData(1001, "{}")]
    [InlineData(8, "")]
    [InlineData(8, "[8]")]
    [InlineData(8, "{oops")]
    [InlineData(8, "{} {}")]
    [InlineData(8, """{"holdout":6}""")]
    [InlineData(8, """{"holdout":8.5}""")]
    [InlineData(8, """{"holdout":"8"}""")]
    [InlineData(8, """{"holdout":null}""")]
    [InlineData(8, """{"holdout":8,"holdout":6}""")]
    [InlineData(8, """{"a":1,"a":2}""")]
    public void An_unusable_holdout_or_parameters_are_refused(int holdout, string parameters)
    {
        var experiment = Experiment.Define("backtest/0123456789abcdef/top_quantile", null, Now);

        Assert.Throws<DomainValidationException>(() => experiment.PreRegister(holdout, parameters));
        Assert.Null(experiment.HoldoutPeriods);
    }
}
