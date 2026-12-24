import math
import random

from gadapt.operations.mutation.candidate_solution_mutation.strict_decision_variable_mutation_rate_determinator import (
    StrictDecisionVariableMutationRateDeterminator,
)


class SuccessfulMutationRate:
    """
    The number of mutated decision variables that made an offspring better than its parents, and how often in a row
    the same number has failed since. It is shared by the candidate solution and its offspring.
    """

    def __init__(self, number_of_mutation_decision_variables: int) -> None:
        self.number_of_mutation_decision_variables = number_of_mutation_decision_variables
        self.failures = 0


class AdaptiveStepDecisionVariableMutationRateDeterminator(StrictDecisionVariableMutationRateDeterminator):
    """
    Repeats the number of mutated decision variables that was successful before. When a mutated offspring is better
    than the better of its parents, the number of its mutated decision variables is remembered in that candidate
    solution. Its offspring inherit it and mutate exactly that many decision variables.

    After MAX_FAILURES offspring in a row that used the remembered number without success, numbers around it are tried,
    random between 1 and twice the remembered number, until an offspring succeeds and its number is remembered instead.
    Without a remembered number, the number is random between 1 and the maximum. The maximum itself, as in the strict
    determinator, would be the only number that is ever tried, and so the only one that can be learned.
    """

    MAX_FAILURES = 5

    def _get_number_of_mutation_decision_variables(self) -> int:
        successful_rate = self.candidate_solution.successful_mutation_rate
        if successful_rate is None:
            return self._random_number(self.max_number_of_mutation_decision_variables)
        number = successful_rate.number_of_mutation_decision_variables
        if successful_rate.failures >= self.MAX_FAILURES:
            return self._random_number(min(2 * number, self.max_number_of_mutation_decision_variables))
        self.max_number_of_mutation_decision_variables = min(number, self.max_number_of_mutation_decision_variables)
        return super()._get_number_of_mutation_decision_variables()

    @staticmethod
    def _random_number(max_number: int) -> int:
        return random.randint(1, max(1, max_number))

    def learn(self, candidate_solution):
        if not candidate_solution.is_mutated:
            return
        parent_cost = candidate_solution.parent_cost_value
        if math.isnan(parent_cost) or math.isnan(candidate_solution.cost_value):
            return
        number_of_mutated = len(candidate_solution.mutated_variables_id_list)
        if candidate_solution.cost_value < parent_cost:
            candidate_solution.successful_mutation_rate = SuccessfulMutationRate(number_of_mutated)
            return
        inherited_rate = candidate_solution.successful_mutation_rate
        if inherited_rate is not None and inherited_rate.number_of_mutation_decision_variables == number_of_mutated:
            inherited_rate.failures += 1
